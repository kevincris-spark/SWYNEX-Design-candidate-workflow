"""Task 01 Validation Test Suite for Candidate Workflow Engine.

Covers the supplied validation-template.csv scenarios (T01 Normal input,
T02 Missing or empty input, T03 Constraint violation) plus Task 01 workflow
transition and duplicate-ID rules.
"""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from workflow_engine import (  # noqa: E402
    attempt_transition,
    enrich_record,
    process_csv,
    validate_record,
)


class TestTask01CandidateWorkflow(unittest.TestCase):
    """Automated validation tests for Task 01 workflow & schema rules."""

    def test_t01_normal_input_and_pending_open_closed_lifecycle(self) -> None:
        """T01: Normal input -- 24 supplied records and Pending -> Open -> Closed by recruiter."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            summary = process_csv(
                PROJECT_ROOT / "input" / "practice-data.csv",
                Path(tmp_dir),
                strict_iso=False,
            )
        self.assertEqual(summary["total_records"], 24)
        self.assertEqual(summary["status_counts"], {"pending": 10, "closed": 5, "open": 9})
        self.assertEqual(summary["reviewer_role_counts"], {"recruiter": 15, "viewer": 9})
        self.assertEqual(summary["date_format_status_counts"], {"PLACEHOLDER_SYNTHETIC": 24})

        # Synthetic normal ISO record completing Pending -> Open -> Closed as recruiter
        synthetic_normal = {
            "application_id": "APPLICATION-9001",
            "role": "requester",
            "status": "pending",
            "submitted_date": "2026-12-17T10:00:00Z",
            "reviewer_role": "recruiter",
        }
        val = validate_record(synthetic_normal, strict_iso=True)
        self.assertEqual(val.validation_status, "PASS")
        self.assertEqual(val.date_format_status, "VALID_ISO_8601")

        step1 = attempt_transition(
            synthetic_normal,
            acting_reviewer_role="recruiter",
            target_status="open",
            strict_iso=True,
        )
        self.assertEqual(step1["decision"], "ALLOWED")
        self.assertEqual(step1["record"]["status"], "open")

        step2 = attempt_transition(
            step1["record"],
            acting_reviewer_role="recruiter",
            target_status="closed",
            strict_iso=True,
        )
        self.assertEqual(step2["decision"], "ALLOWED")
        self.assertEqual(step2["record"]["status"], "closed")
        self.assertTrue(step2["record"]["is_terminal"])

    def test_t02_missing_or_empty_input(self) -> None:
        """T02: Missing/empty input -- empty CSV rejected and missing fields never silently filled."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            empty_csv = tmp_path / "empty-synthetic.csv"
            empty_csv.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                process_csv(empty_csv, tmp_path / "out")
            self.assertIn("Empty input file", str(ctx.exception))

        missing_record = {
            "application_id": "",
            "role": "",
            "status": "pending",
            "submitted_date": "",
            "reviewer_role": "recruiter",
        }
        enriched = enrich_record(missing_record)
        self.assertEqual(enriched["validation_status"], "FAIL")
        self.assertEqual(enriched["date_format_status"], "MISSING")
        self.assertEqual(enriched["application_id"], "")
        self.assertEqual(enriched["role"], "")
        self.assertEqual(enriched["submitted_date"], "")
        self.assertIn("MISSING_REQUIRED_FIELDS", enriched["validation_notes"])

    def test_t03_constraint_violations(self) -> None:
        """T03: Constraint violation -- viewer mutation, Closed -> Open, Open -> Pending, strict ISO."""
        with (PROJECT_ROOT / "input" / "practice-data.csv").open("r", encoding="utf-8") as f:
            rows = {r["application_id"]: r for r in csv.DictReader(f)}

        # 3a. Viewer attempting Pending -> Open
        viewer_attempt = attempt_transition(
            rows["APPLICATION-0002"], acting_reviewer_role="viewer", target_status="open"
        )
        self.assertEqual(viewer_attempt["decision"], "DENIED")
        self.assertEqual(viewer_attempt["code"], "UNAUTHORIZED_VIEWER_READ_ONLY")

        # 3b. Recruiter attempting Closed -> Open (terminal state)
        closed_attempt = attempt_transition(
            rows["APPLICATION-0004"], acting_reviewer_role="recruiter", target_status="open"
        )
        self.assertEqual(closed_attempt["decision"], "DENIED")
        self.assertEqual(closed_attempt["code"], "TERMINAL_STATE_CLOSED")

        # 3c. Recruiter attempting backward Open -> Pending
        backward_attempt = attempt_transition(
            rows["APPLICATION-0011"], acting_reviewer_role="recruiter", target_status="pending"
        )
        self.assertEqual(backward_attempt["decision"], "DENIED")
        self.assertEqual(backward_attempt["code"], "PROHIBITED_TRANSITION")

        # 3d. Strict ISO unit check on placeholder & invalid date
        strict_placeholder = validate_record(rows["APPLICATION-0001"], strict_iso=True)
        self.assertEqual(strict_placeholder.validation_status, "FAIL")

        invalid_rec = {
            "application_id": "APPLICATION-9003",
            "role": "owner",
            "status": "pending",
            "submitted_date": "not-an-iso-date",
            "reviewer_role": "recruiter",
        }
        self.assertEqual(validate_record(invalid_rec).validation_status, "FAIL")

    def test_t04_duplicate_application_id_and_invalid_enums(self) -> None:
        """T04: Duplicate application_id and invalid role/status/reviewer_role rejected."""
        seen = {"APPLICATION-9005"}
        dup = {
            "application_id": "APPLICATION-9005",
            "role": "bad_role",
            "status": "bad_status",
            "submitted_date": "2026-12-17T10:00:00Z",
            "reviewer_role": "bad_reviewer",
        }
        res = validate_record(dup, strict_iso=True, seen_ids=seen)
        self.assertEqual(res.validation_status, "FAIL")
        joined = " ".join(res.errors)
        self.assertIn("DUPLICATE_APPLICATION_ID", joined)
        self.assertIn("INVALID_ROLE", joined)
        self.assertIn("INVALID_STATUS", joined)
        self.assertIn("INVALID_REVIEWER_ROLE", joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
