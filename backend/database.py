"""SQLite database setup and deterministic seeding from supplied CSV inputs.

Reads input/practice-data.csv and input/validation-template.csv without ever
modifying the original CSV files on disk.
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import workflow_engine as we  # noqa: E402

SCHEMA_SQL_PATH = PROJECT_ROOT / "schema" / "database-schema.sql"
DEFAULT_DB_PATH = PROJECT_ROOT / "swynex_portal.db"

SEED_USERS: tuple[tuple[str, str, str, str | None, int], ...] = (
    ("recruiter_admin", "Lead Recruiter (Synthetic)", "recruiter", None, 1),
    ("audit_viewer", "Panel Viewer (Synthetic)", "viewer", None, 1),
    ("candidate_requester", "Applicant Demo - Requester (Synthetic)", "candidate", "requester", 1),
    ("candidate_agent", "Applicant Demo - Agent (Synthetic)", "candidate", "agent", 1),
    ("candidate_owner", "Applicant Demo - Owner (Synthetic)", "candidate", "owner", 1),
)

SEED_STATES: tuple[tuple[str, str, str, str, str, str, str, str, int, int], ...] = (
    (
        "pending",
        "Pending",
        "Application submitted and awaiting initial recruiter review in the intake queue.",
        "submitted_awaiting_review",
        "intake_queue",
        "Begin Review (Pending -> Open), Close Application (Pending -> Closed)",
        "Recruiter",
        "Must have valid application_id, role, status, submitted_date, and reviewer_role; recruiter authority required.",
        0,
        1,
    ),
    (
        "open",
        "Open",
        "Application is actively under recruiter review and evaluation.",
        "in_review_active",
        "active_screening",
        "Close Application (Open -> Closed)",
        "Recruiter",
        "Only recruiters may advance from Pending or close an Open application; viewers and candidates are read-only.",
        0,
        2,
    ),
    (
        "closed",
        "Closed",
        "Final terminal state. Application review has concluded and record is immutable.",
        "application_closed",
        "archived_closed",
        "None (Terminal State)",
        "Terminal / Archived",
        "Terminal state: no outgoing transitions permitted for any role.",
        1,
        3,
    ),
)

SEED_TRANSITIONS: tuple[tuple[str, str, str, str, str, str, int], ...] = (
    (
        "WT-01",
        "pending",
        "open",
        "Begin Review",
        "recruiter",
        "Requires authenticated recruiter role; candidate and viewer actors are blocked.",
        1,
    ),
    (
        "WT-02",
        "pending",
        "closed",
        "Close Pending Application",
        "recruiter",
        "Requires authenticated recruiter role; moves application directly to terminal Closed state.",
        1,
    ),
    (
        "WT-03",
        "open",
        "closed",
        "Close Open Application",
        "recruiter",
        "Requires authenticated recruiter role; finalizes active review into terminal Closed state.",
        1,
    ),
)

DEFAULT_TEST_EXPECTATIONS: dict[str, str] = {
    "T01": "All 24 supplied records validate and import cleanly; permitted Pending -> Open -> Closed transition succeeds for recruiter.",
    "T02": "Empty CSV or missing required fields (role, submitted_date) fail validation without silently replacing missing values.",
    "T03": "Constraint violations (viewer/candidate mutation, Closed -> Open transition, invalid role/status, duplicate ID) are rejected by backend.",
}


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and Row factory enabled."""
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH, *, force_reset: bool = False) -> None:
    """Initialize schema and seed reference tables and CSV inputs if empty or reset."""
    if force_reset and db_path.exists():
        db_path.unlink()

    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    conn = get_connection(db_path)
    try:
        conn.executescript(schema_sql)

        # Seed users
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            conn.executemany(
                """
                INSERT INTO users (username, display_name, account_type, mapped_application_role, is_synthetic)
                VALUES (?, ?, ?, ?, ?)
                """,
                SEED_USERS,
            )

        # Seed workflow states
        if conn.execute("SELECT COUNT(*) FROM workflow_states").fetchone()[0] == 0:
            conn.executemany(
                """
                INSERT INTO workflow_states (
                    state_key, display_name, description, candidate_state_label,
                    recruiter_state_label, allowed_actions, responsible_role,
                    transition_conditions, is_terminal, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                SEED_STATES,
            )

        # Seed workflow transitions
        if conn.execute("SELECT COUNT(*) FROM workflow_transitions").fetchone()[0] == 0:
            conn.executemany(
                """
                INSERT INTO workflow_transitions (
                    id, from_state, to_state, action_name, allowed_account_types,
                    transition_condition, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                SEED_TRANSITIONS,
            )

        # Seed applications from input/practice-data.csv (preserving values verbatim)
        if conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0:
            owner_map = {
                row["mapped_application_role"]: row["id"]
                for row in conn.execute(
                    "SELECT id, mapped_application_role FROM users WHERE mapped_application_role IS NOT NULL"
                ).fetchall()
            }
            practice_csv = PROJECT_ROOT / "input" / "practice-data.csv"
            with practice_csv.open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))

            for row in rows:
                date_status = we.classify_submitted_date(row.get("submitted_date"))
                conn.execute(
                    """
                    INSERT INTO applications (
                        application_id, role, status, submitted_date, reviewer_role,
                        date_format_status, source_origin, synthetic_owner_user_id
                    ) VALUES (?, ?, ?, ?, ?, ?, 'supplied_practice_csv', ?)
                    """,
                    (
                        row["application_id"],
                        row["role"],
                        row["status"],
                        row["submitted_date"],
                        row["reviewer_role"],
                        date_status,
                        owner_map.get(row["role"]),
                    ),
                )

        # Seed validation_results from input/validation-template.csv as PENDING
        if conn.execute("SELECT COUNT(*) FROM validation_results").fetchone()[0] == 0:
            template_csv = PROJECT_ROOT / "input" / "validation-template.csv"
            with template_csv.open("r", encoding="utf-8", newline="") as f:
                t_rows = list(csv.DictReader(f))
            for t in t_rows:
                tid = t["test_id"]
                expected = t.get("expected") or DEFAULT_TEST_EXPECTATIONS.get(tid, "")
                observed = t.get("observed") or ""
                pass_fail = (t.get("pass_fail") or "").strip().upper()
                if pass_fail not in ("PASS", "FAIL", "PENDING"):
                    pass_fail = "PENDING"
                evidence = t.get("evidence") or ""
                conn.execute(
                    """
                    INSERT INTO validation_results (
                        test_id, test_case, expected, observed, pass_fail, evidence
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (tid, t["test_case"], expected, observed, pass_fail, evidence),
                )

        conn.commit()
    finally:
        conn.close()


def fetch_dict_rows(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Execute SELECT and return list of plain dicts."""
    return [dict(r) for r in conn.execute(sql, params).fetchall()]
