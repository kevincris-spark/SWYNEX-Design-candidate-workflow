"""Integration tests for SWYNEX FastAPI + SQLite Recruitment Portal API."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend import database as db  # noqa: E402
from backend import main as api_main  # noqa: E402


class TestRecruitmentPortalAPI(unittest.TestCase):
    """End-to-end API tests against an isolated SQLite database."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_portal.db"
        db.init_db(self.db_path, force_reset=True)

        def override_get_db():
            conn = db.get_connection(self.db_path)
            try:
                yield conn
            finally:
                conn.close()

        api_main.app.dependency_overrides[api_main.get_db] = override_get_db
        self.client = TestClient(api_main.app)

    def tearDown(self) -> None:
        api_main.app.dependency_overrides.clear()
        self.tmp_dir.cleanup()

    def test_dashboard_and_initial_seed(self) -> None:
        res = self.client.get("/api/dashboard", headers={"X-Actor-Username": "recruiter_admin"})
        self.assertEqual(res.status_code, 200)
        stats = res.json()["stats"]
        self.assertEqual(stats["total"], 24)
        self.assertEqual(stats["pending"], 10)
        self.assertEqual(stats["open"], 9)
        self.assertEqual(stats["closed"], 5)
        # Initial validation template records must start PENDING, not PASS
        val_res = self.client.get("/api/validation")
        self.assertEqual(val_res.status_code, 200)
        statuses = {r["test_id"]: r["pass_fail"] for r in val_res.json()["items"]}
        self.assertEqual(statuses, {"T01": "PENDING", "T02": "PENDING", "T03": "PENDING"})

    def test_recruiter_transitions_and_terminal_guard(self) -> None:
        # Pending -> Open
        r1 = self.client.post(
            "/api/applications/APPLICATION-0001/transition",
            headers={"X-Actor-Username": "recruiter_admin"},
            json={"target_status": "open", "note": "Screening started"},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["application"]["status"], "open")

        # Invalid backward transition Open -> Pending
        r_back = self.client.post(
            "/api/applications/APPLICATION-0001/transition",
            headers={"X-Actor-Username": "recruiter_admin"},
            json={"target_status": "pending"},
        )
        self.assertEqual(r_back.status_code, 400)

        # Open -> Closed
        r2 = self.client.post(
            "/api/applications/APPLICATION-0001/transition",
            headers={"X-Actor-Username": "recruiter_admin"},
            json={"target_status": "closed"},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["application"]["status"], "closed")

        # Terminal Closed -> Open blocked
        r3 = self.client.post(
            "/api/applications/APPLICATION-0001/transition",
            headers={"X-Actor-Username": "recruiter_admin"},
            json={"target_status": "open"},
        )
        self.assertEqual(r3.status_code, 409)

    def test_viewer_and_candidate_rbac_blocked_by_backend(self) -> None:
        # Viewer blocked from transitioning
        r_view = self.client.post(
            "/api/applications/APPLICATION-0002/transition",
            headers={"X-Actor-Username": "audit_viewer"},
            json={"target_status": "open"},
        )
        self.assertEqual(r_view.status_code, 403)

        # Candidate scoped to own mapped role (requester) and blocked from mutations
        r_cand_list = self.client.get(
            "/api/applications?page_size=50",
            headers={"X-Actor-Username": "candidate_requester"},
        )
        self.assertEqual(r_cand_list.status_code, 200)
        items = r_cand_list.json()["items"]
        self.assertEqual(len(items), 6)
        self.assertTrue(all(i["role"] == "requester" for i in items))

        # Candidate cannot view another role's application
        r_cand_other = self.client.get(
            "/api/applications/APPLICATION-0001",  # role=owner
            headers={"X-Actor-Username": "candidate_requester"},
        )
        self.assertEqual(r_cand_other.status_code, 403)

        # Candidate cannot change status of own application
        r_cand_mut = self.client.post(
            "/api/applications/APPLICATION-0006/transition",  # role=requester, pending
            headers={"X-Actor-Username": "candidate_requester"},
            json={"target_status": "open"},
        )
        self.assertEqual(r_cand_mut.status_code, 403)

    def test_csv_import_validation_and_live_validation_runner(self) -> None:
        csv_body = (
            "application_id,role,status,submitted_date,reviewer_role\n"
            "APPLICATION-9101,requester,pending,Submitted Date 1,recruiter\n"
            "APPLICATION-0001,owner,pending,Submitted Date 1,recruiter\n"
            "APPLICATION-9102,bad_role,bad_status,,bad_reviewer\n"
        )
        imp = self.client.post(
            "/api/applications/import-text",
            headers={"X-Actor-Username": "recruiter_admin"},
            json={"csv_text": csv_body, "source_origin": "synthetic_test"},
        )
        self.assertEqual(imp.status_code, 200)
        data = imp.json()
        self.assertEqual(data["imported_count"], 1)
        self.assertEqual(data["rejected_count"], 2)
        self.assertEqual(data["imported_ids"], ["APPLICATION-9101"])

        # Execute T01-T03 via backend validation endpoints
        for tid in ("T01", "T02", "T03"):
            run = self.client.post(
                f"/api/validation/run/{tid}",
                headers={"X-Actor-Username": "recruiter_admin"},
            )
            self.assertEqual(run.status_code, 200)
            self.assertEqual(run.json()["item"]["pass_fail"], "PASS")


if __name__ == "__main__":
    unittest.main(verbosity=2)
