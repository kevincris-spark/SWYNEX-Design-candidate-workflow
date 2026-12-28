"""Automated HTTP validation suite for SWYNEX Task 02: Build Application API.

Tests run against a real ThreadingHTTPServer bound to an ephemeral port with a
temporary SQLite database so `input/practice-data.csv` and local dev DB are untouched.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.api_server import make_server  # noqa: E402
from src.db import ApplicationDB  # noqa: E402

INPUT_CSV = PROJECT_ROOT / "input" / "practice-data.csv"


def _http(opener, url: str, method: str = "GET", payload: dict | str | None = None) -> tuple[int, dict]:
    if isinstance(payload, dict):
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
    elif isinstance(payload, str):
        data = payload.encode("utf-8")
        headers = {"Content-Type": "application/json"}
    else:
        data = None
        headers = {}
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        with err:
            return err.code, json.loads(err.read().decode("utf-8"))


class TestTask02ApplicationAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        self.csv_hash_before = hashlib.sha256(INPUT_CSV.read_bytes()).hexdigest()
        self.server = make_server("127.0.0.1", 0, db_path=self.db_path, seed_csv=INPUT_CSV)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.opener = build_opener(ProxyHandler({}))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self._tmp.cleanup()

    def test_t01_normal_input_list_create_and_status_lifecycle(self) -> None:
        """T01: Normal input -- list 24 seeded records, create synthetic APPLICATION-9001, transition pending->open->closed."""
        st, health = _http(self.opener, f"{self.base}/health")
        self.assertEqual(st, 200)
        self.assertEqual(health["total_records"], 24)

        st, summary = _http(self.opener, f"{self.base}/api/summary")
        self.assertEqual(st, 200)
        self.assertEqual(summary["status_counts"], {"pending": 10, "open": 9, "closed": 5})
        self.assertEqual(summary["role_counts"], {"owner": 10, "agent": 8, "requester": 6})
        self.assertEqual(summary["reviewer_role_counts"], {"recruiter": 15, "viewer": 9})

        st, filtered = _http(self.opener, f"{self.base}/api/applications?status=pending&reviewer_role=recruiter")
        self.assertEqual(st, 200)
        self.assertGreater(filtered["count"], 0)
        self.assertTrue(all(r["status"] == "pending" and r["reviewer_role"] == "recruiter" for r in filtered["records"]))

        payload = {
            "application_id": "APPLICATION-9001",
            "role": "requester",
            "status": "pending",
            "submitted_date": "2026-12-29T10:00:00Z",
            "reviewer_role": "recruiter",
        }
        st, created = _http(self.opener, f"{self.base}/api/applications", "POST", payload)
        self.assertEqual(st, 201)
        self.assertEqual(created["record"]["source"], "synthetic_api")
        self.assertEqual(created["record"]["date_format_status"], "VALID_ISO_8601")

        st, s1 = _http(
            self.opener,
            f"{self.base}/api/applications/APPLICATION-9001/status",
            "PATCH",
            {"status": "open", "acting_reviewer_role": "recruiter"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(s1["allowed"])
        self.assertEqual(s1["to_status"], "open")

        st, s2 = _http(
            self.opener,
            f"{self.base}/api/applications/APPLICATION-9001/status",
            "PATCH",
            {"status": "closed", "acting_reviewer_role": "recruiter"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(s2["record"]["is_terminal"])

        st, hist = _http(self.opener, f"{self.base}/api/applications/APPLICATION-9001/history")
        self.assertEqual(st, 200)
        self.assertEqual([h["code"] for h in hist["history"]], ["CREATED", "TRANSITION_APPLIED", "TRANSITION_APPLIED"])

    def test_t02_missing_or_empty_input(self) -> None:
        """T02: Missing/empty input -- empty body, malformed JSON, and blank required fields return 400."""
        st, empty_res = _http(self.opener, f"{self.base}/api/applications", "POST", "")
        self.assertEqual(st, 400)
        self.assertEqual(empty_res["code"], "INVALID_JSON")

        st, bad_json = _http(self.opener, f"{self.base}/api/applications", "POST", "{bad-json")
        self.assertEqual(st, 400)
        self.assertEqual(bad_json["code"], "INVALID_JSON")

        missing_payload = {
            "application_id": "",
            "role": "",
            "status": "pending",
            "submitted_date": "",
            "reviewer_role": "recruiter",
        }
        st, res = _http(self.opener, f"{self.base}/api/applications", "POST", missing_payload)
        self.assertEqual(st, 400)
        self.assertEqual(res["code"], "VALIDATION_FAILED")
        self.assertEqual(res["date_format_status"], "MISSING")
        self.assertTrue(any("MISSING_REQUIRED_FIELDS" in e for e in res["errors"]))

        st, no_actor = _http(
            self.opener,
            f"{self.base}/api/applications/APPLICATION-0001/status",
            "PATCH",
            {"status": "open"},
        )
        self.assertEqual(st, 400)
        self.assertEqual(no_actor["code"], "MISSING_ACTING_REVIEWER_ROLE")

    def test_t03_constraint_violations_rbac_and_transitions(self) -> None:
        """T03: Constraint violation -- viewer denied (403), closed terminal (409), open->pending denied (409), strict ISO (400)."""
        st, v_res = _http(
            self.opener,
            f"{self.base}/api/applications/APPLICATION-0002/status",
            "PATCH",
            {"status": "open", "acting_reviewer_role": "viewer"},
        )
        self.assertEqual(st, 403)
        self.assertEqual(v_res["code"], "UNAUTHORIZED_VIEWER_READ_ONLY")

        st, c_res = _http(
            self.opener,
            f"{self.base}/api/applications/APPLICATION-0004/status",
            "PATCH",
            {"status": "open", "acting_reviewer_role": "recruiter"},
        )
        self.assertEqual(st, 409)
        self.assertEqual(c_res["code"], "TERMINAL_STATE_CLOSED")

        st, b_res = _http(
            self.opener,
            f"{self.base}/api/applications/APPLICATION-0011/status",
            "PATCH",
            {"status": "pending", "acting_reviewer_role": "recruiter"},
        )
        self.assertEqual(st, 409)
        self.assertEqual(b_res["code"], "PROHIBITED_TRANSITION")

        st, iso_res = _http(
            self.opener,
            f"{self.base}/api/applications?strict_iso=true",
            "POST",
            {
                "application_id": "APPLICATION-9002",
                "role": "agent",
                "status": "pending",
                "submitted_date": "Submitted Date 6",
                "reviewer_role": "viewer",
            },
        )
        self.assertEqual(st, 400)
        self.assertEqual(iso_res["date_format_status"], "PLACEHOLDER_SYNTHETIC")

    def test_t04_duplicate_id_and_invalid_enums(self) -> None:
        """T04: Duplicate application_id returns 409; invalid role/status/reviewer_role/date return 400."""
        st, dup = _http(
            self.opener,
            f"{self.base}/api/applications",
            "POST",
            {
                "application_id": "APPLICATION-0001",
                "role": "owner",
                "status": "pending",
                "submitted_date": "2026-12-29",
                "reviewer_role": "recruiter",
            },
        )
        self.assertEqual(st, 409)
        self.assertEqual(dup["code"], "DUPLICATE_APPLICATION_ID")

        st, bad_enum = _http(
            self.opener,
            f"{self.base}/api/applications",
            "POST",
            {
                "application_id": "BAD-ID",
                "role": "admin",
                "status": "interviewed",
                "submitted_date": "not-a-date",
                "reviewer_role": "manager",
            },
        )
        self.assertEqual(st, 400)
        joined = "; ".join(bad_enum["errors"])
        for token in ("INVALID_APPLICATION_ID", "INVALID_ROLE", "INVALID_STATUS", "INVALID_REVIEWER_ROLE", "INVALID_SUBMITTED_DATE_UNIT"):
            self.assertIn(token, joined)

    def test_t05_not_found_and_invalid_filter(self) -> None:
        """T05: Unknown application ID returns 404; invalid query filter returns 400."""
        st, nf1 = _http(self.opener, f"{self.base}/api/applications/APPLICATION-9999")
        self.assertEqual(st, 404)
        self.assertEqual(nf1["code"], "NOT_FOUND")

        st, nf2 = _http(
            self.opener,
            f"{self.base}/api/applications/APPLICATION-9999/status",
            "PATCH",
            {"status": "open", "acting_reviewer_role": "recruiter"},
        )
        self.assertEqual(st, 404)
        self.assertEqual(nf2["code"], "NOT_FOUND")

        st, bf = _http(self.opener, f"{self.base}/api/applications?status=unknown")
        self.assertEqual(st, 400)
        self.assertEqual(bf["code"], "INVALID_FILTER")

    def test_t06_sqlite_persistence_and_csv_immutability(self) -> None:
        """T06: Created synthetic record persists in SQLite while input/practice-data.csv stays unchanged."""
        _http(
            self.opener,
            f"{self.base}/api/applications",
            "POST",
            {
                "application_id": "APPLICATION-9003",
                "role": "owner",
                "status": "open",
                "submitted_date": "2026-12-29T11:30:00Z",
                "reviewer_role": "recruiter",
            },
        )
        reopened = ApplicationDB(db_path=self.db_path, seed_csv=INPUT_CSV)
        rec = reopened.get_application("APPLICATION-9003")
        self.assertIsNotNone(rec)
        self.assertEqual(rec["status"], "open")
        self.assertEqual(rec["source"], "synthetic_api")

        csv_hash_after = hashlib.sha256(INPUT_CSV.read_bytes()).hexdigest()
        self.assertEqual(self.csv_hash_before, csv_hash_after)


if __name__ == "__main__":
    unittest.main()
