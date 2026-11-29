from typing import List, Dict, Any, Optional
from db.connection import execute_query, get_db_cursor

# Contributions from current students, mirrored from the students' Google Form sheet.
# Students are not alumni, so they live in their own table and never appear in the alumni
# directory, RSVP headcounts or the public alumni honour roll.
STUDENT_CONTRIBUTIONS_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS `student_contributions` (
        `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
        `meet_id` BIGINT NOT NULL,
        `sheet_row` INT NULL,
        `full_name` VARCHAR(200) NOT NULL,
        `email` VARCHAR(255) NULL,
        `contact_email` VARCHAR(255) NULL,
        `enrollment_no` VARCHAR(100) NULL,
        `course` VARCHAR(100) NULL,
        `graduation_year` SMALLINT NULL,
        `amount` DECIMAL(12, 2) NOT NULL DEFAULT 0,
        `currency` CHAR(3) NOT NULL DEFAULT 'INR',
        `transaction_reference` VARCHAR(255) NULL,
        `upi_id` VARCHAR(255) NULL,
        `payment_screenshot_path` VARCHAR(1000) NULL,
        `question` TEXT NULL,
        `submitted_at` DATETIME NULL,
        `synced_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY `idx_student_contrib_meet` (`meet_id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

_FIELDS = ("sheet_row", "full_name", "email", "contact_email", "enrollment_no", "course", "graduation_year",
           "amount", "transaction_reference", "upi_id", "payment_screenshot_path", "question", "submitted_at")


def ensure_student_contributions_table() -> None:
    execute_query(STUDENT_CONTRIBUTIONS_TABLE_SQL, commit=True)


def replace_student_contributions(meet_id: int, records: List[Dict[str, Any]]) -> int:
    """Mirror the student sheet: the sheet is the source of truth, so the meet's rows are replaced in one transaction."""
    columns = ", ".join(("meet_id",) + _FIELDS)
    placeholders = ", ".join(["%s"] * (len(_FIELDS) + 1))
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("DELETE FROM student_contributions WHERE meet_id = %s", (meet_id,))
        if records:
            cursor.executemany(
                f"INSERT INTO student_contributions ({columns}) VALUES ({placeholders})",
                [(meet_id,) + tuple(r.get(f) for f in _FIELDS) for r in records],
            )
    return len(records)


def _filters(meet_id: Optional[int], search: Optional[str]):
    conditions, params = ["1=1"], []
    if meet_id:
        conditions.append("meet_id = %s")
        params.append(meet_id)
    if search:
        conditions.append("(full_name LIKE %s OR email LIKE %s OR enrollment_no LIKE %s OR transaction_reference LIKE %s)")
        params.extend([f"%{search}%"] * 4)
    return " AND ".join(conditions), params


def get_student_contributions(meet_id: Optional[int] = None, search: Optional[str] = None,
                              limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    where, params = _filters(meet_id, search)
    sql = f"""
        SELECT id, meet_id, sheet_row, full_name, email, contact_email, enrollment_no, course, graduation_year,
               amount, currency, transaction_reference, upi_id, payment_screenshot_path, question, submitted_at
        FROM student_contributions
        WHERE {where}
        ORDER BY submitted_at DESC, id DESC
        LIMIT %s OFFSET %s
    """
    return execute_query(sql, tuple(params + [limit, offset]), fetch_all=True) or []


def get_student_contributions_count(meet_id: Optional[int] = None, search: Optional[str] = None) -> int:
    where, params = _filters(meet_id, search)
    row = execute_query(f"SELECT COUNT(id) AS count FROM student_contributions WHERE {where}", tuple(params), fetch_one=True)
    return row["count"] if row else 0


def get_student_contribution_stats(meet_id: Optional[int] = None) -> Dict[str, Any]:
    """Same shape as get_contribution_stats; students are counted by enrollment no. (or name when it is missing)."""
    where, params = _filters(meet_id, None)
    sql = f"""
        SELECT COUNT(id) AS total_submissions,
               COALESCE(SUM(amount), 0) AS total_submitted_amount,
               COUNT(DISTINCT COALESCE(NULLIF(TRIM(enrollment_no), ''), LOWER(full_name))) AS distinct_contributors
        FROM student_contributions
        WHERE {where}
    """
    try:
        stats = execute_query(sql, tuple(params), fetch_one=True)
    except Exception:
        stats = None  # table not created yet (first start before migrations ran)
    return stats or {"total_submissions": 0, "total_submitted_amount": 0, "distinct_contributors": 0}
