"""Validation test suite for Candidate & Recruiter Workflow Engine.

Covers the required cases from validation-template.csv (T01 Normal input,
T02 Missing or empty input, T03 Constraint violation) plus RBAC and uniqueness
edge cases using clearly labeled synthetic test fixtures.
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


class TestCandidateWorkflow(unittest.TestCase):
    """Automated validation tests for workflow state machine and schema rules."""

    def test_t01_normal_input_practice_batch_and_lifecycle(self) -> None:
        """T01: Normal input -- supplied 24-record CSV and full ISO-8601 lifecycle."""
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

        # Full end-to-end synthetic ISO-8601 normal application lifecycle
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
            synthetic_normal, actor_role="recruiter", target_stage="open", strict_iso=True
        )
        self.assertEqual(step1["decision"], "ALLOWED")
        self.assertEqual(step1["record"]["candidate_state"], "in_review_active")
        self.assertEqual(step1["record"]["recruiter_state"], "active_screening")

        step2 = attempt_transition(
            step1["record"], actor_role="recruiter", target_stage="interview", strict_iso=True
        )
        self.assertEqual(step2["decision"], "ALLOWED")
        self.assertEqual(step2["record"]["candidate_state"], "interview_scheduled")

        step3 = attempt_transition(
            step2["record"], actor_role="recruiter", target_stage="offer", strict_iso=True
        )
        self.assertEqual(step3["decision"], "ALLOWED")
        self.assertEqual(step3["record"]["candidate_state"], "offer_extended")

        step4 = attempt_transition(
            step3["record"], actor_role="requester", target_stage="hired", strict_iso=True
        )
        self.assertEqual(step4["decision"], "ALLOWED")
        self.assertEqual(step4["record"]["status"], "closed")
        self.assertTrue(step4["record"]["is_terminal"])

    def test_t02_missing_or_empty_input(self) -> None:
        """T02: Missing/empty input -- empty CSV rejected and blank fields never silently filled."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            empty_csv = tmp_path / "empty-synthetic.csv"
            empty_csv.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                process_csv(empty_csv, tmp_path / "out")
            self.assertIn("Empty input file", str(ctx.exception))

            header_only_csv = tmp_path / "header-only-synthetic.csv"
            header_only_csv.write_text(
                "application_id,role,status,submitted_date,reviewer_role\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx_rows:
                process_csv(header_only_csv, tmp_path / "out2")
            self.assertIn("zero data rows", str(ctx_rows.exception))

        # Synthetic record with blank role and missing submitted_date
        missing_record = {
            "application_id": "APPLICATION-9002",
            "role": "",
            "status": "pending",
            "submitted_date": "",
            "reviewer_role": "recruiter",
        }
        enriched = enrich_record(missing_record)
        self.assertEqual(enriched["validation_status"], "FAIL")
        self.assertEqual(enriched["date_format_status"], "MISSING")
        # Verify missing values were NOT silently replaced
        self.assertEqual(enriched["role"], "")
        self.assertEqual(enriched["submitted_date"], "")
        self.assertIn("MISSING_REQUIRED_FIELDS: role, submitted_date", enriched["validation_notes"])

    def test_t03_constraint_violation_rbac_terminal_and_unit(self) -> None:
        """T03: Constraint violation -- viewer RBAC denial, terminal immutability, and strict ISO."""
        with (PROJECT_ROOT / "input" / "practice-data.csv").open("r", encoding="utf-8") as f:
            rows = {r["application_id"]: r for r in csv.DictReader(f)}

        # 3a. Read-only viewer attempting pending -> open on APPLICATION-0002
        viewer_attempt = attempt_transition(
            rows["APPLICATION-0002"], actor_role="viewer", target_stage="open"
        )
        self.assertEqual(viewer_attempt["decision"], "DENIED")
        self.assertEqual(viewer_attempt["code"], "UNAUTHORIZED_VIEWER_READ_ONLY")

        # 3b. Recruiter attempting to reopen terminal closed record APPLICATION-0004
        terminal_attempt = attempt_transition(
            rows["APPLICATION-0004"], actor_role="recruiter", target_stage="open"
        )
        self.assertEqual(terminal_attempt["decision"], "DENIED")
        self.assertEqual(terminal_attempt["code"], "TERMINAL_STATE_IMMUTABLE")

        # 3c. Strict ISO unit constraint violation on placeholder date & invalid date
        strict_placeholder = validate_record(rows["APPLICATION-0001"], strict_iso=True)
        self.assertEqual(strict_placeholder.validation_status, "FAIL")
        self.assertEqual(strict_placeholder.date_format_status, "PLACEHOLDER_SYNTHETIC")

        invalid_date_rec = {
            "application_id": "APPLICATION-9003",
            "role": "owner",
            "status": "pending",
            "submitted_date": "not-an-iso-date",
            "reviewer_role": "recruiter",
        }
        invalid_date_val = validate_record(invalid_date_rec, strict_iso=False)
        self.assertEqual(invalid_date_val.validation_status, "FAIL")
        self.assertEqual(invalid_date_val.date_format_status, "INVALID_FORMAT")

    def test_t04_candidate_cannot_self_approve_screening(self) -> None:
        """T04: Submitter role (requester) cannot self-advance pending -> open."""
        synthetic_rec = {
            "application_id": "APPLICATION-9004",
            "role": "requester",
            "status": "pending",
            "submitted_date": "2026-12-17T10:05:00Z",
            "reviewer_role": "recruiter",
        }
        res = attempt_transition(
            synthetic_rec, actor_role="requester", target_stage="open", strict_iso=True
        )
        self.assertEqual(res["decision"], "DENIED")
        self.assertEqual(res["code"], "UNAUTHORIZED_ROLE_FOR_TRANSITION")

    def test_t05_duplicate_application_id_rejected(self) -> None:
        """T05: Duplicate application_id within a batch is flagged as FAIL."""
        seen: set[str] = set()
        first = {
            "application_id": "APPLICATION-9005",
            "role": "agent",
            "status": "pending",
            "submitted_date": "2026-12-17T10:10:00Z",
            "reviewer_role": "recruiter",
        }
        second = dict(first)
        res1 = validate_record(first, strict_iso=True, seen_ids=seen)
        res2 = validate_record(second, strict_iso=True, seen_ids=seen)
        self.assertEqual(res1.validation_status, "PASS")
        self.assertEqual(res2.validation_status, "FAIL")
        self.assertTrue(any("DUPLICATE_APPLICATION_ID" in e for e in res2.errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
