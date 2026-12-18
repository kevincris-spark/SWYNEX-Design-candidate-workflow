"""Localhost HTTP server for the Simulated Recruitment Portal workflow UI.

Serves a static single-page UI from web/index.html and exposes JSON endpoints
backed directly by src/workflow_engine.py using an in-memory session copy of
input/practice-data.csv (never mutating the original input files).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import workflow_engine as we  # noqa: E402


class PortalSessionState:
    """In-memory session store initialized from input/practice-data.csv."""

    def __init__(self, root: Path = PROJECT_ROOT) -> None:
        self.root = root
        self.records: list[dict[str, Any]] = []
        self.audit_log: list[dict[str, Any]] = []
        self.reset()

    def reset(self) -> None:
        input_csv = self.root / "input" / "practice-data.csv"
        with input_csv.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        seen: set[str] = set()
        self.records = [we.enrich_record(r, strict_iso=False, seen_ids=seen) for r in rows]
        self.audit_log = []

    def summary(self) -> dict[str, Any]:
        return {
            "total_records": len(self.records),
            "status_counts": dict(Counter(r["status"] for r in self.records)),
            "candidate_state_counts": dict(Counter(r["candidate_state"] for r in self.records)),
            "recruiter_state_counts": dict(Counter(r["recruiter_state"] for r in self.records)),
            "reviewer_role_counts": dict(Counter(r["reviewer_role"] for r in self.records)),
            "reviewer_can_transition_counts": dict(
                Counter(str(r["reviewer_can_transition"]) for r in self.records)
            ),
            "date_format_status_counts": dict(
                Counter(r["date_format_status"] for r in self.records)
            ),
        }

    def validation_results(self) -> list[dict[str, str]]:
        val_csv = self.root / "validation" / "validation-results.csv"
        if not val_csv.exists():
            return []
        with val_csv.open("r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def data_dictionary(self) -> list[dict[str, str]]:
        dict_csv = self.root / "input" / "data-dictionary.csv"
        if not dict_csv.exists():
            return []
        with dict_csv.open("r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def schema_doc(self) -> dict[str, Any]:
        schema_path = self.root / "schema" / "application-schema.json"
        if not schema_path.exists():
            return {}
        return json.loads(schema_path.read_text(encoding="utf-8"))

    def test_log(self) -> str:
        log_path = self.root / "validation" / "test-evidence.log"
        if not log_path.exists():
            return ""
        return log_path.read_text(encoding="utf-8")

    def stage_map_list(self) -> list[dict[str, Any]]:
        return [
            {
                "workflow_stage": stage,
                "portal_status": portal_status,
                "candidate_state": cand_state,
                "recruiter_state": rec_state,
                "is_terminal": is_terminal,
            }
            for stage, (portal_status, cand_state, rec_state, is_terminal) in we.STAGE_STATE_MAP.items()
        ]

    def transition_rules_list(self) -> list[dict[str, Any]]:
        return [
            {
                "transition_id": tid,
                "from_stage": from_s,
                "to_stage": to_s,
                "allowed_actors": sorted(actors),
            }
            for (from_s, to_s), (tid, actors) in we.TRANSITION_RULES.items()
        ]


SESSION = PortalSessionState()


class PortalHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the local candidate workflow portal."""

    server_version = "SwynexWorkflowPortal/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep stdout clean while still logging requests concisely
        sys.stdout.write(f"[portal] {self.address_string()} - {format % args}\n")
        sys.stdout.flush()

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_path: Path) -> None:
        body = html_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self._send_html(PROJECT_ROOT / "web" / "index.html")
            return
        if parsed.path == "/api/state":
            self._send_json(
                HTTPStatus.OK,
                {
                    "dataset_label": "synthetic-practice-dataset",
                    "summary": SESSION.summary(),
                    "records": SESSION.records,
                    "audit_log": SESSION.audit_log,
                    "transition_rules": SESSION.transition_rules_list(),
                    "stage_map": SESSION.stage_map_list(),
                    "validation_results": SESSION.validation_results(),
                    "data_dictionary": SESSION.data_dictionary(),
                    "schema": SESSION.schema_doc(),
                    "test_log": SESSION.test_log(),
                },
            )
            return
        if parsed.path == "/api/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            body = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})
            return

        if parsed.path == "/api/transition":
            app_id = str(body.get("application_id") or "").strip()
            actor_role = str(body.get("actor_role") or "").strip()
            target_stage = str(body.get("target_stage") or "").strip()

            idx = next(
                (i for i, r in enumerate(SESSION.records) if r["application_id"] == app_id),
                None,
            )
            if idx is None:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": f"Application {app_id!r} not found"},
                )
                return

            current = SESSION.records[idx]
            result = we.attempt_transition(
                current, actor_role=actor_role, target_stage=target_stage
            )
            if result["decision"] == "ALLOWED":
                updated = dict(result["record"])
                updated["allowed_submitter_transitions"] = we.get_allowed_transitions(
                    updated["workflow_stage"], updated["role"]
                )
                updated["allowed_reviewer_transitions"] = we.get_allowed_transitions(
                    updated["workflow_stage"], updated["reviewer_role"]
                )
                updated["reviewer_can_transition"] = bool(
                    updated["allowed_reviewer_transitions"]
                )
                SESSION.records[idx] = updated
                result["record"] = updated

            audit_entry = {
                "application_id": result["application_id"],
                "actor_role": result["actor_role"],
                "from_stage": result["from_stage"],
                "to_stage": result["to_stage"],
                "decision": result["decision"],
                "code": result["code"],
                "reason": result["reason"],
            }
            SESSION.audit_log.insert(0, audit_entry)

            self._send_json(
                HTTPStatus.OK,
                {
                    "result": result,
                    "summary": SESSION.summary(),
                    "records": SESSION.records,
                    "audit_log": SESSION.audit_log,
                },
            )
            return

        if parsed.path == "/api/validate":
            strict_iso = bool(body.get("strict_iso", False))
            raw_record = {
                "application_id": body.get("application_id", ""),
                "role": body.get("role", ""),
                "status": body.get("status", ""),
                "submitted_date": body.get("submitted_date", ""),
                "reviewer_role": body.get("reviewer_role", ""),
            }
            enriched = we.enrich_record(raw_record, strict_iso=strict_iso)
            self._send_json(HTTPStatus.OK, {"enriched": enriched, "strict_iso": strict_iso})
            return

        if parsed.path == "/api/reset":
            SESSION.reset()
            self._send_json(
                HTTPStatus.OK,
                {
                    "summary": SESSION.summary(),
                    "records": SESSION.records,
                    "audit_log": SESSION.audit_log,
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), PortalHandler)
    print(f"SWYNEX Candidate Workflow Portal running at http://localhost:{port}/")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run local Candidate Workflow Portal.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
