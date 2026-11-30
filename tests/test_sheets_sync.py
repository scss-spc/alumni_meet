import pytest
from unittest.mock import patch, MagicMock
from services.sheets_service import (
    clean_header_text,
    detect_column_mapping,
    parse_year,
    parse_attendance_status,
    parse_guest_count,
    parse_amount,
    parse_recognition_preference,
    GoogleSheetsConnector
)
from services.sync_service import perform_sync, get_sync_status
from services.scheduler_service import get_scheduler_info
from app import create_app

def test_clean_header_text():
    """Test header text cleanup removes brackets, punctuation, and extra whitespace."""
    assert clean_header_text("Full Name (as per degree)") == "full name"
    assert clean_header_text("Graduation Year / Batch (e.g. 2018)") == "graduation year batch"
    assert clean_header_text("Will you be attending the alumni meet?") == "will you be attending the alumni meet"

def test_detect_column_mapping():
    """Test flexible fuzzy mapping of Google Form headers to canonical DB field names."""
    headers = [
        "Timestamp",
        "Your Full Name",
        "Email Address",
        "WhatsApp / Mobile Number",
        "Year of Passing (Batch)",
        "Course / Degree Program",
        "Current Organization / Employer",
        "Designation / Job Title",
        "Current City of Residence",
        "Will you be attending the Alumni Meet?",
        "Number of Accompanying Guests",
        "Dietary Preference",
        "Suggestions / Messages for Batchmates",
        "Contribution Amount (INR)",
        "Transaction Reference / UTR ID",
        "Upload Payment Screenshot Link",
        "Public Recognition Preference"
    ]
    mapping = detect_column_mapping(headers)

    assert mapping["full_name"] == "Your Full Name"
    assert mapping["email"] == "Email Address"
    assert mapping["phone"] == "WhatsApp / Mobile Number"
    assert mapping["graduation_year"] == "Year of Passing (Batch)"
    assert mapping["course"] == "Course / Degree Program"
    assert mapping["organization"] == "Current Organization / Employer"
    assert mapping["designation"] == "Designation / Job Title"
    assert mapping["current_location"] == "Current City of Residence"
    assert mapping["attending"] == "Will you be attending the Alumni Meet?"
    assert mapping["guest_count"] == "Number of Accompanying Guests"
    # Meal preference is no longer collected; a leftover form column must not be mapped onto another field.
    assert "Dietary Preference" not in mapping.values()
    assert mapping["suggestions"] == "Suggestions / Messages for Batchmates"
    assert mapping["amount"] == "Contribution Amount (INR)"
    assert mapping["transaction_reference"] == "Transaction Reference / UTR ID"
    assert mapping["payment_screenshot_path"] == "Upload Payment Screenshot Link"
    assert mapping["recognition_type"] == "Public Recognition Preference"

def test_value_parsers():
    """Test robustness of individual value parsing helpers."""
    # Year
    assert parse_year("2018") == 2018
    assert parse_year("Batch 2020") == 2020
    assert parse_year(1995) == 1995
    assert parse_year("Invalid") is None

    # Attending
    assert parse_attendance_status("Yes") == "yes"
    assert parse_attendance_status("YES") == "yes"
    assert parse_attendance_status("confirmed") == "yes"
    assert parse_attendance_status("No") == "no"
    assert parse_attendance_status("cannot attend") == "no"
    # Exact answers used on the live Google Form
    assert parse_attendance_status("Yes, definitely.") == "yes"
    assert parse_attendance_status("Maybe/ Tentative") == "maybe"
    assert parse_attendance_status("Will support/connect Virtually.") == "virtual"
    assert parse_attendance_status("Unable to attend.") == "no"
    assert parse_attendance_status("Unable to attend") == "no"
    # Unknown/blank answers must not inflate the confirmed headcount
    assert parse_attendance_status(None) == "maybe"
    assert parse_attendance_status("") == "maybe"

    # Guest Count
    assert parse_guest_count("0") == 0
    assert parse_guest_count("2 guests") == 2
    assert parse_guest_count(3) == 3
    assert parse_guest_count("") == 0

    # Amount
    assert parse_amount("5000") == 5000.0
    assert parse_amount("₹10,500.50") == 10500.50
    assert parse_amount("$250") == 250.0
    assert parse_amount(None) == 0.0

    # Recognition Preference
    assert parse_recognition_preference("Anonymous") == "fully_anonymous"
    assert parse_recognition_preference("Full Recognition (Name, Batch, Org)") == "public"
    assert parse_recognition_preference("Name and Batch Only") == "semi_anonymous"
    assert parse_recognition_preference("Name and Organization") == "semi_anonymous"
    assert parse_recognition_preference("Name Only") == "semi_anonymous"

@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client

def test_perform_sync_with_mock_records():
    """Test full database sync pipeline with simulated normalized records."""
    mock_records = [
        {
            "row_number": 2,
            "full_name": "Sync Test Alumnus 1",
            "email": "synctest1@scss.jnu.ac.in",
            "phone": "+91 9876543210",
            "graduation_year": 2019,
            "course": "MCA",
            "organization": "Google India",
            "designation": "Staff Engineer",
            "current_location": "Bangalore",
            "attending": True,
            "guest_count": 1,
            "total_attendees": 2,
            "suggestions": "Looking forward to meeting batchmates!",
            "amount": 5000.0,
            "transaction_reference": "UPI/SYNC/TEST/001",
            "payment_screenshot_path": "https://drive.google.com/file/d/test-file-id-1/view",
            "recognition_type": "full_recognition"
        },
        {
            "row_number": 3,
            "full_name": "Sync Test Alumnus 2",
            "email": "synctest2@scss.jnu.ac.in",
            "phone": "+91 9876543211",
            "graduation_year": 2015,
            "course": "M.Tech CS",
            "organization": "Microsoft",
            "designation": "Principal Architect",
            "current_location": "Hyderabad",
            "attending": False,
            "guest_count": 0,
            "total_attendees": 0,
            "suggestions": "Cannot attend in person but wishing all the best.",
            "amount": 10000.0,
            "transaction_reference": "UPI/SYNC/TEST/002",
            "payment_screenshot_path": None,
            "recognition_type": "name_and_batch"
        }
    ]

    with patch("services.sync_service.get_alumnus_by_email", return_value=None), \
         patch("services.sync_service.create_alumnus", side_effect=[101, 102]) as mock_create_alumni, \
         patch("services.sync_service.save_meet_response") as mock_save_response, \
         patch("services.sync_service.create_contribution") as mock_create_contrib, \
         patch("services.sync_service.get_contribution_by_reference", return_value=None), \
         patch("services.sync_service.save_recognition_preference") as mock_save_recog, \
         patch("services.sync_service.log_audit_action"):

        result = perform_sync(meet_id=1, triggered_by="unit_test", records_override=mock_records)

        assert result["success"] is True
        assert result["metrics"]["total_rows"] == 2
        assert result["metrics"]["alumni_created"] == 2
        assert result["metrics"]["responses_synced"] == 2
        assert result["metrics"]["contributions_logged"] == 2
        assert mock_create_alumni.call_count == 2
        assert mock_save_response.call_count == 2
        assert mock_create_contrib.call_count == 2
        assert mock_save_recog.call_count == 2

def test_sync_api_endpoints(client):
    """Test sync API routes authentication and responses."""
    # Unauthorized access check
    res_status = client.get("/api/admin/sync/status")
    assert res_status.status_code == 401

    res_trigger = client.post("/api/admin/sync/trigger")
    assert res_trigger.status_code == 401

    # Authenticated session
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["user_email"] = "admin@scss.jnu.ac.in"
        sess["user_role"] = "organizer"

    # Status check
    res_status = client.get("/api/admin/sync/status")
    assert res_status.status_code == 200
    data = res_status.get_json()
    assert data["success"] is True
    assert "sync_state" in data
    assert "scheduler" in data

    # Trigger with mock
    with patch("routes.api.perform_sync", return_value={"success": True, "message": "Synced 5 records."}):
        res_trigger = client.post("/api/admin/sync/trigger")
        assert res_trigger.status_code == 200
        assert res_trigger.get_json()["success"] is True

def test_scheduler_info():
    """Test scheduler info output structure."""
    info = get_scheduler_info()
    assert "auto_sync_enabled" in info
    assert "interval_hours" in info
    assert info["interval_hours"] == 24


# ---------- manually added rows that share an email ----------

def test_rows_sharing_a_placeholder_or_borrowed_email_become_separate_people():
    from services.sheets_service import assign_identity_emails, detect_column_mapping

    mapping = detect_column_mapping(["Timestamp", "Email Address", "Full Name", "Email  ID"])
    assert mapping["email"] == "Email Address" and mapping["contact_email"] == "Email  ID"

    def rec(row, name, email, contact, year=2010):
        return {"row_number": row, "full_name": name, "email": email, "contact_email": contact,
                "graduation_year": year}

    records = assign_identity_emails([
        rec(9, "Nishant Upadhyay", "nishant@gmail.com", "nishant@gmail.com"),
        rec(16, "Ashish Yadav", "na@gmail.com", "NA"),
        rec(20, "Shreya Rai", "shreya@gmail.com", "shreya@gmail.com"),
        rec(37, "Shruti Agrawal", "shreya@gmail.com", "shruti@gmail.com"),  # borrowed a friend's email
        rec(39, "Nishant  upadhyay ", "nishant@gmail.com", "nishant@gmail.com"),  # resubmission, same person
        rec(42, "Amit Kumar Jha", "na@gmail.com", "na@gmail.com", 2004),     # no real email anywhere
        rec(43, "Shekhar kagdiyal", "na@gmail.com", "shekhar@gmail.com"),
    ])
    emails = {r["row_number"]: r["email"] for r in records}
    assert emails[16] == "ashish.yadav@no-email.invalid"  # a placeholder is never an identity
    assert emails[37] == "shruti@gmail.com"
    assert emails[9] == emails[39] == "nishant@gmail.com"
    assert emails[42] == "amit.kumar.jha@no-email.invalid"
    assert emails[43] == "shekhar@gmail.com"
    assert len({emails[k] for k in (16, 20, 37, 42, 43)}) == 5


def test_placeholder_login_email_uses_real_contact_email_and_results_are_stable():
    from services.sheets_service import assign_identity_emails

    rows = lambda: [{"row_number": 2, "full_name": "Priya", "email": "na@gmail.com",
                     "contact_email": "Priya@Example.in", "graduation_year": 2012},
                    {"row_number": 3, "full_name": "Ravi", "email": "test@gmail.com",
                     "contact_email": "", "graduation_year": None},
                    {"row_number": 4, "full_name": "Ravi", "email": "test@gmail.com",
                     "contact_email": "", "graduation_year": None}]
    first = [r["email"] for r in assign_identity_emails(rows())]
    assert first == ["priya@example.in", "ravi@no-email.invalid", "ravi@no-email.invalid"]
    assert first == [r["email"] for r in assign_identity_emails(rows())]


def test_student_sheet_rows_are_normalized():
    from services.sheets_service import normalize_student_rows
    headers = ["Timestamp", "Email Address", " Full Name", "Enrollment No.", "Course", "Graduating Year", "Email Id:",
               "Contribution Amount", "Upload the screenshot of your payment.", "Transaction no/ UPI Reference no.",
               "Your UPI ID", "Any questions you would like to ask alumni for speaker sessions?"]
    rows = [
        dict(zip(headers, ["11/29/2026 23:14:54", "a@gmail.com", "Nistha  Mitra ", "26/10/JC/018", "MCA", "2028",
                           "a@jnu.ac.in", "350", "https://drive.google.com/open?id=x", "619178312812",
                           "a@upi", "N/A"])),
        dict(zip(headers, [""] * len(headers))),  # blank row is skipped
    ]
    records, col_map = normalize_student_rows(rows)
    assert col_map["upi_id"] == "Your UPI ID"
    assert col_map["transaction_reference"] == "Transaction no/ UPI Reference no."
    assert len(records) == 1
    rec = records[0]
    assert rec["full_name"] == "Nistha Mitra" and rec["amount"] == 350.0 and rec["graduation_year"] == 2028
    assert rec["enrollment_no"] == "26/10/JC/018" and rec["upi_id"] == "a@upi" and rec["question"] is None
    assert rec["submitted_at"].year == 2026 and rec["sheet_row"] == 2


def test_faculty_sheet_rows_are_normalized():
    from services.sheets_service import normalize_faculty_rows
    rows = [{"Faculty Name": "Satish  Sir ", "Contribution Amount": "₹1,000"},
            {"Faculty Name": "", "Contribution Amount": ""},
            {"Faculty Name": "No Amount", "Contribution Amount": ""}]
    records, col_map = normalize_faculty_rows(rows)
    assert col_map == {"full_name": "Faculty Name", "amount": "Contribution Amount"}
    assert records == [{"sheet_row": 2, "full_name": "Satish Sir", "amount": 1000.0}]



def test_generated_identity_ignores_batch():
    from services.sheets_service import assign_identity_emails
    mk = lambda year: assign_identity_emails([{"row_number": 50, "full_name": "Raj  Bhatt", "email": "na@gmail.com",
                                               "contact_email": "NA", "graduation_year": year}])[0]["email"]
    assert mk(None) == mk(2004) == "raj.bhatt@no-email.invalid"


def test_identity_reconciliation_keeps_edited_rows_and_drops_stale_duplicates():
    from services.sync_service import plan_identity_reconciliation
    alumni = [
        {"id": 1, "full_name": "Raj Bhatt", "email": "raj.bhatt.na@no-email.invalid", "graduation_year": None},
        {"id": 2, "full_name": "Raj Bhatt", "email": "raj.bhatt.2004@no-email.invalid", "graduation_year": 2004},
        {"id": 3, "full_name": "Ashish Yadav", "email": "na@gmail.com", "graduation_year": 2019},
        {"id": 4, "full_name": "Real Person", "email": "real@gmail.com", "graduation_year": 2010},  # not in sheet
        {"id": 5, "full_name": "Gone Person", "email": "gone.person@no-email.invalid", "graduation_year": 2001},
    ]
    records = [
        {"row_number": 51, "full_name": "Raj Bhatt", "email": "raj.bhatt@no-email.invalid", "graduation_year": 2004},
        {"row_number": 15, "full_name": "ashish  yadav", "email": "ashish.yadav@no-email.invalid", "graduation_year": 2019},
    ]
    plan = plan_identity_reconciliation(records, alumni)
    assert [(r["alumni"]["id"], r["new_email"]) for r in plan["renames"]] == [
        (2, "raj.bhatt@no-email.invalid"), (3, "ashish.yadav@no-email.invalid")]
    assert sorted(a["id"] for a in plan["deletions"]) == [1, 5]  # real-email records are never auto-deleted
