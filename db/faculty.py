from typing import List, Dict, Any, Optional
from db.connection import execute_query, get_db_cursor

# Contributions from faculty / teachers, mirrored from the faculty Google Sheet (name + amount only).
FACULTY_CONTRIBUTIONS_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS `faculty_contributions` (
        `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
        `meet_id` BIGINT NOT NULL,
        `sheet_row` INT NULL,
        `full_name` VARCHAR(200) NOT NULL,
        `amount` DECIMAL(12, 2) NOT NULL DEFAULT 0,
        `currency` CHAR(3) NOT NULL DEFAULT 'INR',
        `synced_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY `idx_faculty_contrib_meet` (`meet_id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""


def ensure_faculty_contributions_table() -> None:
    execute_query(FACULTY_CONTRIBUTIONS_TABLE_SQL, commit=True)


def replace_faculty_contributions(meet_id: int, records: List[Dict[str, Any]]) -> int:
    """Mirror the faculty sheet: the meet's rows are replaced in one transaction."""
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("DELETE FROM faculty_contributions WHERE meet_id = %s", (meet_id,))
        if records:
            cursor.executemany(
                "INSERT INTO faculty_contributions (meet_id, sheet_row, full_name, amount) VALUES (%s, %s, %s, %s)",
                [(meet_id, r.get("sheet_row"), r["full_name"], r["amount"]) for r in records],
            )
    return len(records)


def _filters(meet_id: Optional[int], search: Optional[str]):
    conditions, params = ["1=1"], []
    if meet_id:
        conditions.append("meet_id = %s")
        params.append(meet_id)
    if search:
        conditions.append("full_name LIKE %s")
        params.append(f"%{search}%")
    return " AND ".join(conditions), params


def get_faculty_contributions(meet_id: Optional[int] = None, search: Optional[str] = None,
                              limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    where, params = _filters(meet_id, search)
    sql = f"""
        SELECT id, meet_id, sheet_row, full_name, amount, currency, synced_at
        FROM faculty_contributions
        WHERE {where}
        ORDER BY sheet_row ASC, id ASC
        LIMIT %s OFFSET %s
    """
    return execute_query(sql, tuple(params + [limit, offset]), fetch_all=True) or []


def get_faculty_contributions_count(meet_id: Optional[int] = None, search: Optional[str] = None) -> int:
    where, params = _filters(meet_id, search)
    row = execute_query(f"SELECT COUNT(id) AS count FROM faculty_contributions WHERE {where}", tuple(params), fetch_one=True)
    return row["count"] if row else 0


def get_faculty_contribution_stats(meet_id: Optional[int] = None) -> Dict[str, Any]:
    """Same shape as get_contribution_stats."""
    where, params = _filters(meet_id, None)
    sql = f"""
        SELECT COUNT(id) AS total_submissions,
               COALESCE(SUM(amount), 0) AS total_submitted_amount,
               COUNT(DISTINCT LOWER(TRIM(full_name))) AS distinct_contributors
        FROM faculty_contributions
        WHERE {where}
    """
    try:
        stats = execute_query(sql, tuple(params), fetch_one=True)
    except Exception:
        stats = None  # table not created yet
    return stats or {"total_submissions": 0, "total_submitted_amount": 0, "distinct_contributors": 0}
