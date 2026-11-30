import json
import logging
import threading
from datetime import datetime
from typing import Dict, Any, Optional, List

from config import Config
from services.sheets_service import (
    GoogleSheetsConnector, normalize_student_rows, normalize_faculty_rows, is_placeholder_email, name_key
)
from db.students import replace_student_contributions
from db.faculty import replace_faculty_contributions
from db.alumni import get_alumnus_by_email, create_alumnus, update_alumnus, list_alumni_identities, set_alumnus_email
from db.meets import save_meet_response, get_active_meet
from db.contributions import (
    create_contribution,
    get_contribution_by_reference,
    get_existing_contribution_for_sync,
    save_recognition_preference
)
from db.audit import log_audit_action

logger = logging.getLogger(__name__)

# Thread-safe sync state tracker
_sync_lock = threading.Lock()
_sync_state: Dict[str, Any] = {
    "last_sync_time": None,
    "status": "IDLE",  # IDLE, RUNNING, SUCCESS, ERROR
    "message": "No sync performed yet in this session.",
    "is_syncing": False,
    "metrics": {
        "total_rows": 0,
        "alumni_created": 0,
        "alumni_updated": 0,
        "responses_synced": 0,
        "contributions_logged": 0,
        "errors_count": 0,
    },
    "column_mapping": {},
    "last_error": None
}

def get_sync_status() -> Dict[str, Any]:
    """Retrieve current synchronization status and telemetry."""
    with _sync_lock:
        return dict(_sync_state)

def _resolve_meet_id(meet_id: Optional[int]) -> int:
    if meet_id:
        return meet_id
    active_meet = get_active_meet()
    return active_meet["id"] if active_meet else Config.CURRENT_MEET_ID


# Mirrored contribution sheets other than the alumni form. Each one replaces its table on every sync.
MIRRORED_SHEETS: Dict[str, Dict[str, Any]] = {
    "students": {
        "label": "student", "plural": "student contributions", "env_var": "STUDENT_SHEET_ID",
        "sheet_id": lambda: Config.STUDENT_SHEET_ID, "sheet_name": lambda: Config.STUDENT_SHEET_NAME,
        "normalize": normalize_student_rows, "replace": replace_student_contributions,
        "audit_action": "student_sheet_sync",
    },
    "teachers": {
        "label": "faculty", "plural": "faculty contributions", "env_var": "FACULTY_SHEET_ID",
        "sheet_id": lambda: Config.FACULTY_SHEET_ID, "sheet_name": lambda: Config.FACULTY_SHEET_NAME,
        "normalize": normalize_faculty_rows, "replace": replace_faculty_contributions,
        "audit_action": "faculty_sheet_sync",
    },
}

# Telemetry per mirrored sheet (kept apart from the alumni sync state, which is read under the sync lock)
_mirror_states: Dict[str, Dict[str, Any]] = {
    key: {"last_sync_time": None, "status": "IDLE", "is_syncing": False, "synced": 0, "column_mapping": {},
          "last_error": None, "message": f"No {cfg['label']} sheet sync performed yet in this session."}
    for key, cfg in MIRRORED_SHEETS.items()
}


def get_mirror_sync_status(kind: str) -> Dict[str, Any]:
    return dict(_mirror_states[kind])


def get_student_sync_status() -> Dict[str, Any]:
    return get_mirror_sync_status("students")


def _fetch_mirror_records(kind: str):
    cfg = MIRRORED_SHEETS[kind]
    connector = GoogleSheetsConnector(
        sheet_id=cfg["sheet_id"](),
        sheet_name=cfg["sheet_name"](),
        service_account_file=Config.GOOGLE_SERVICE_ACCOUNT_FILE,
        service_account_json=Config.GOOGLE_SERVICE_ACCOUNT_JSON
    )
    raw_rows = connector.fetch_raw_data()
    records, col_map = cfg["normalize"](raw_rows)
    if raw_rows and not {"full_name", "amount"} <= set(col_map):
        # Don't wipe the stored rows because the sheet came back in an unexpected shape.
        raise ValueError(f"{cfg['label'].capitalize()} sheet columns not recognised "
                         f"(found: {list(raw_rows[0].keys())[:6]}).")
    return records, col_map


def test_mirror_sheet_connection(kind: str) -> Dict[str, Any]:
    """Read a mirrored sheet without writing to the DB."""
    if not MIRRORED_SHEETS[kind]["sheet_id"]():
        return {"configured": False, "success": True, "total_records": 0, "column_mapping": {}}
    try:
        records, col_map = _fetch_mirror_records(kind)
        return {"configured": True, "success": True, "total_records": len(records),
                "total_amount": sum(r["amount"] for r in records), "column_mapping": col_map}
    except Exception as e:
        logger.error(f"{kind} sheet connection test failed: {e}", exc_info=True)
        return {"configured": True, "success": False, "error": str(e), "total_records": 0, "column_mapping": {}}


def test_student_sheet_connection() -> Dict[str, Any]:
    return test_mirror_sheet_connection("students")


def test_sheet_connection(sheet: str = "alumni") -> Dict[str, Any]:
    """
    Test connectivity to one Google Sheet ("alumni", "students" or "teachers") without writing to DB.
    Returns connection diagnosis, row count, and detected column mapping.
    """
    if sheet in MIRRORED_SHEETS:
        cfg = MIRRORED_SHEETS[sheet]
        result = test_mirror_sheet_connection(sheet)
        if not result["configured"]:
            return {"success": False, "error": f"{cfg['env_var']} is not configured.", "column_mapping": {}}
        if result["success"]:
            result["message"] = (f"Connected to the {cfg['label']} sheet. Found {result['total_records']} "
                                 f"contributions (₹{result['total_amount']:,.2f}).")
        return result

    connector = GoogleSheetsConnector(
        sheet_id=Config.GOOGLE_SHEET_ID,
        sheet_name=Config.GOOGLE_SHEET_NAME,
        csv_url=Config.GOOGLE_SHEET_CSV_URL,
        service_account_file=Config.GOOGLE_SERVICE_ACCOUNT_FILE,
        service_account_json=Config.GOOGLE_SERVICE_ACCOUNT_JSON
    )

    try:
        records, col_map = connector.fetch_and_normalize()
        return {
            "success": True,
            "message": f"Connected to the alumni sheet. Found {len(records)} valid response rows.",
            "total_records": len(records),
            "column_mapping": col_map,
            "sample": records[:2] if records else []
        }
    except Exception as e:
        logger.error(f"Sheet connection test failed: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
            "sheet_id": Config.GOOGLE_SHEET_ID,
            "has_service_account": bool(Config.GOOGLE_SERVICE_ACCOUNT_FILE or Config.GOOGLE_SERVICE_ACCOUNT_JSON)
        }


def sync_mirror_sheet(kind: str, meet_id: int) -> Dict[str, Any]:
    """Mirror one sheet into its table. No-op when it is not configured."""
    if not MIRRORED_SHEETS[kind]["sheet_id"]():
        return {"configured": False, "synced": 0}
    records, col_map = _fetch_mirror_records(kind)
    logger.info(f"Detected {kind} sheet column mappings: {col_map}")
    synced = MIRRORED_SHEETS[kind]["replace"](meet_id, records)
    return {"configured": True, "synced": synced, "column_mapping": col_map}


def sync_student_contributions(meet_id: int) -> Dict[str, Any]:
    return sync_mirror_sheet("students", meet_id)


def _run_mirror_sync(kind: str, meet_id: int, triggered_by: str, user_id: Optional[int]) -> Dict[str, Any]:
    """Sync one mirrored sheet and record telemetry + audit. Never raises. Caller holds the sync lock."""
    cfg = MIRRORED_SHEETS[kind]
    st = _mirror_states[kind]
    st.update(is_syncing=True, status="RUNNING", last_error=None,
              message=f"{cfg['label'].capitalize()} sheet sync started (Trigger: {triggered_by})...")
    try:
        result = sync_mirror_sheet(kind, meet_id)
        if not result["configured"]:
            st.update(status="IDLE", message=f"{cfg['env_var']} is not configured; {cfg['label']} sheet skipped.")
            return {"success": True, "configured": False, "message": st["message"]}
        st.update(status="SUCCESS", synced=result["synced"], column_mapping=result.get("column_mapping") or {},
                  message=f"Synced {result['synced']} {cfg['plural']}.")
        outcome = {"success": True, "configured": True, "synced": result["synced"], "message": st["message"]}
    except Exception as e:
        logger.error(f"{kind} sheet sync failed: {e}", exc_info=True)
        st.update(status="ERROR", last_error=str(e), message=f"{cfg['label'].capitalize()} sheet sync failed: {e}")
        outcome = {"success": False, "configured": True, "error": str(e)}
    finally:
        st["is_syncing"] = False
        st["last_sync_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        log_audit_action(action=cfg["audit_action"], entity_type="google_sheet", entity_id=meet_id, user_id=user_id,
                         new_value=json.dumps({"trigger": triggered_by, **{k: v for k, v in outcome.items() if k != "message"}}))
    except Exception as audit_err:
        logger.warning(f"Could not write audit log for {kind} sync: {audit_err}")
    return outcome


def perform_mirror_sync(kind: str, meet_id: Optional[int] = None, triggered_by: str = "admin",
                        user_id: Optional[int] = None) -> Dict[str, Any]:
    """Sync only one mirrored sheet ("students" or "teachers")."""
    if not _sync_lock.acquire(blocking=False):
        return {"success": False, "error": "A synchronization process is already in progress.", "status": "RUNNING"}
    try:
        return _run_mirror_sync(kind, _resolve_meet_id(meet_id), triggered_by, user_id)
    except Exception as e:  # e.g. meet lookup failed
        logger.error(f"{kind} sync failed: {e}", exc_info=True)
        return {"success": False, "error": str(e)}
    finally:
        _sync_lock.release()
        try:
            from routes.public import clear_public_cache
            clear_public_cache()
        except Exception:
            pass


def perform_student_sync(meet_id: Optional[int] = None, triggered_by: str = "admin",
                         user_id: Optional[int] = None) -> Dict[str, Any]:
    return perform_mirror_sync("students", meet_id, triggered_by, user_id)


def plan_identity_reconciliation(records: List[Dict[str, Any]], alumni: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Line up database alumni with the sheet before syncing.

    People without a real email are stored under a placeholder/generated address. When organizers edit such a
    row (fill in the batch, swap na@gmail.com for a real email, ...) the address the sheet now produces differs
    from the stored one. Without this step the sync would create a second person and keep the old one forever.

    * renames:   an unmatched sheet row takes over the leftover placeholder record with the same name
                 (same batch preferred), keeping its contributions and RSVP.
    * deletions: placeholder records that still match no sheet row (e.g. the row was removed from the sheet).
                 Records with real emails are never deleted automatically.
    """
    sheet_emails = {r["email"] for r in records}
    by_email = {a["email"]: a for a in alumni}
    spare = [a for a in alumni if is_placeholder_email(a["email"]) and a["email"] not in sheet_emails]
    renames = []
    for rec in records:
        email = rec["email"]
        if email in by_email:
            continue
        same_name = [a for a in spare if name_key(a["full_name"]) == name_key(rec["full_name"])]
        if not same_name:
            continue
        pick = next((a for a in same_name if a.get("graduation_year") == rec.get("graduation_year")), same_name[-1])
        spare.remove(pick)
        by_email[email] = pick
        renames.append({"alumni": pick, "new_email": email, "row_number": rec.get("row_number")})
    return {"renames": renames, "deletions": spare}


def preview_identity_reconciliation() -> Dict[str, Any]:
    """Dry run of plan_identity_reconciliation against the live sheet and database (writes nothing)."""
    connector = GoogleSheetsConnector(
        sheet_id=Config.GOOGLE_SHEET_ID, sheet_name=Config.GOOGLE_SHEET_NAME, csv_url=Config.GOOGLE_SHEET_CSV_URL,
        service_account_file=Config.GOOGLE_SERVICE_ACCOUNT_FILE, service_account_json=Config.GOOGLE_SERVICE_ACCOUNT_JSON
    )
    records, _ = connector.fetch_and_normalize()
    return plan_identity_reconciliation(records, list_alumni_identities())


def perform_sync(
    meet_id: Optional[int] = None,
    triggered_by: str = "scheduler",
    user_id: Optional[int] = None,
    records_override: Optional[List[Dict[str, Any]]] = None,
    include_students: bool = True
) -> Dict[str, Any]:
    """
    Execute full sync pipeline from Google Sheet responses into the database.
    Thread-safe and atomic per-alumnus. Also syncs the student and faculty sheets unless include_students=False
    (the alumni page's "Sync Now" syncs only the alumni sheet).
    """
    global _sync_state

    # Acquire lock or return if sync is already running
    if not _sync_lock.acquire(blocking=False):
        return {
            "success": False,
            "error": "A synchronization process is already in progress.",
            "status": "RUNNING"
        }

    try:
        _sync_state["is_syncing"] = True
        _sync_state["status"] = "RUNNING"
        _sync_state["message"] = f"Synchronization started (Trigger: {triggered_by})..."
        _sync_state["last_error"] = None

        target_meet_id = _resolve_meet_id(meet_id)

        logger.info(f"Starting Google Sheet Sync for Meet ID {target_meet_id} (Trigger: {triggered_by})")

        # Step 1: Fetch and normalize records
        if records_override is not None:
            records = records_override
            col_map = {"custom_records": "provided"}
        else:
            connector = GoogleSheetsConnector(
                sheet_id=Config.GOOGLE_SHEET_ID,
                sheet_name=Config.GOOGLE_SHEET_NAME,
                csv_url=Config.GOOGLE_SHEET_CSV_URL,
                service_account_file=Config.GOOGLE_SERVICE_ACCOUNT_FILE,
                service_account_json=Config.GOOGLE_SERVICE_ACCOUNT_JSON
            )
            records, col_map = connector.fetch_and_normalize()

        # Step 1b: carry renamed placeholder identities over to their existing records (sheet data only)
        plan = {"renames": [], "deletions": []}
        if records_override is None and records:
            plan = plan_identity_reconciliation(records, list_alumni_identities())
            for item in plan["renames"]:
                logger.info(f"Row {item['row_number']}: '{item['alumni']['full_name']}' now syncs as "
                            f"{item['new_email']} (was {item['alumni']['email']}).")
                set_alumnus_email(item["alumni"]["id"], item["new_email"])

        metrics = {
            "identities_updated": len(plan["renames"]),
            "stale_removed": 0,
            "total_rows": len(records),
            "alumni_created": 0,
            "alumni_updated": 0,
            "responses_synced": 0,
            "contributions_logged": 0,
            "errors_count": 0
        }
        row_errors: List[Dict[str, Any]] = []

        # Step 2: Ingest each record into database
        for rec in records:
            row_num = rec.get("row_number", "?")
            try:
                email = rec["email"]
                existing_alumnus = get_alumnus_by_email(email)

                if existing_alumnus:
                    alumni_id = existing_alumnus["id"]
                    # Merge update: update fields if provided in sheet
                    update_payload = {
                        "full_name": rec.get("full_name") or existing_alumnus.get("full_name"),
                        "graduation_year": rec.get("graduation_year") or existing_alumnus.get("graduation_year"),
                        "course": rec.get("course") or existing_alumnus.get("course"),
                        "phone": rec.get("phone") or existing_alumnus.get("phone"),
                        "organization": rec.get("organization") or existing_alumnus.get("organization"),
                        "designation": rec.get("designation") or existing_alumnus.get("designation"),
                        "current_location": rec.get("current_location") or existing_alumnus.get("current_location")
                    }
                    update_alumnus(alumni_id, update_payload)
                    metrics["alumni_updated"] += 1
                else:
                    alumni_id = create_alumnus(rec)
                    metrics["alumni_created"] += 1

                # Save Meet Response
                response_payload = {
                    "meet_id": target_meet_id,
                    "alumni_id": alumni_id,
                    "attending": rec.get("attending", True),
                    "attendance_status": rec.get("attendance_status"),
                    "guest_count": rec.get("guest_count", 0),
                    "total_attendees": rec.get("total_attendees", 1),
                    "suggestions": rec.get("suggestions")
                }
                save_meet_response(response_payload)
                metrics["responses_synced"] += 1

                # Save Contribution if amount or reference provided
                amount = rec.get("amount", 0.0)
                tx_ref = rec.get("transaction_reference")
                screenshot = rec.get("payment_screenshot_path")

                if amount > 0 or tx_ref or screenshot:
                    # Intelligently check for duplicate contribution across reference, screenshot, or alumnus
                    existing_contrib = get_existing_contribution_for_sync(
                        meet_id=target_meet_id,
                        alumni_id=alumni_id,
                        tx_ref=tx_ref,
                        screenshot=screenshot,
                        amount=amount
                    )
                    if not existing_contrib:
                        contrib_payload = {
                            "meet_id": target_meet_id,
                            "alumni_id": alumni_id,
                            "amount": amount,
                            "currency": "INR",
                            "transaction_reference": tx_ref,
                            "payment_screenshot_path": screenshot,
                            "notes": f"Auto-synced from Google Sheet (Row {row_num})"
                        }
                        create_contribution(contrib_payload)
                        metrics["contributions_logged"] += 1

                # Save Public Recognition Preference
                save_recognition_preference(target_meet_id, alumni_id, rec.get("recognition_type", "name_only"))

            except Exception as e:
                logger.error(f"Error processing row {row_num} for email {rec.get('email')}: {e}")
                metrics["errors_count"] += 1
                row_errors.append({"row": row_num, "email": rec.get("email"), "error": str(e)})

        # Step 3: remove placeholder-only records that no longer match any sheet row
        for stale in plan["deletions"]:
            try:
                from services.alumni_service import delete_single_alumnus
                delete_single_alumnus(stale["id"], user_id=user_id)
                metrics["stale_removed"] += 1
                logger.info(f"Removed '{stale['full_name']}' ({stale['email']}): no longer in the sheet.")
            except Exception as e:
                metrics["errors_count"] += 1
                row_errors.append({"row": "-", "email": stale["email"], "error": f"Could not remove stale record: {e}"})

        # Log audit trail
        sync_summary_str = json.dumps({
            "trigger": triggered_by,
            "metrics": metrics,
            "row_errors": row_errors[:5]  # limit error payload size
        })
        try:
            log_audit_action(
                action="google_sheet_sync",
                entity_type="google_sheet",
                entity_id=target_meet_id,
                user_id=user_id,
                new_value=sync_summary_str
            )
        except Exception as audit_err:
            logger.warning(f"Could not write audit log for sync: {audit_err}")

        # Update telemetry
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _sync_state["last_sync_time"] = now_iso
        _sync_state["status"] = "SUCCESS" if metrics["errors_count"] == 0 else "PARTIAL_SUCCESS"
        _sync_state["message"] = (
            f"Synced {metrics['total_rows']} responses ({metrics['alumni_created']} new alumni, "
            f"{metrics['alumni_updated']} updated, {metrics['contributions_logged']} contributions)."
        )
        if metrics["identities_updated"] or metrics["stale_removed"]:
            _sync_state["message"] += (f" Matched {metrics['identities_updated']} edited row(s) to existing alumni; "
                                       f"removed {metrics['stale_removed']} record(s) no longer in the sheet.")
        _sync_state["metrics"] = metrics
        _sync_state["column_mapping"] = col_map
        _sync_state["row_errors"] = row_errors

        logger.info(f"Sync complete: {_sync_state['message']}")
        return {
            "success": True,
            "message": _sync_state["message"],
            "metrics": metrics,
            "column_mapping": col_map,
            "row_errors": row_errors
        }

    except Exception as e:
        logger.error(f"Sync failed with unhandled exception: {e}", exc_info=True)
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _sync_state["last_sync_time"] = now_iso
        _sync_state["status"] = "ERROR"
        _sync_state["message"] = f"Sync failed: {str(e)}"
        _sync_state["last_error"] = str(e)
        return {
            "success": False,
            "error": str(e)
        }

    finally:
        _sync_state["is_syncing"] = False
        # The student sheet is independent: it runs even when the alumni sheet failed.
        if include_students and records_override is None:
            for kind in MIRRORED_SHEETS:
                try:
                    _run_mirror_sync(kind, _resolve_meet_id(meet_id), triggered_by, user_id)
                except Exception as e:
                    logger.error(f"{kind} sheet sync could not start: {e}")
        _sync_lock.release()
        # New responses/contributions should show on public pages straight away.
        try:
            from routes.public import clear_public_cache
            clear_public_cache()
        except Exception:
            pass
