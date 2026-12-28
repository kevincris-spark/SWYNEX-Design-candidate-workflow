"""Generate reproducible output/ artifacts from the live Task 02 API against a temporary DB.

Does NOT modify `input/practice-data.csv` or the persistent `data/applications.db`.
"""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.api_server import make_server  # noqa: E402


def _req(opener, url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(request, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        with err:
            return err.code, json.loads(err.read().decode("utf-8"))


def export_all() -> None:
    output_dir = PROJECT_ROOT / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    opener = build_opener(ProxyHandler({}))

    with tempfile.TemporaryDirectory() as tmp:
        tmp_db = Path(tmp) / "export.db"
        server = make_server("127.0.0.1", 0, db_path=tmp_db)
        port = server.server_port
        base = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            _, list_res = _req(opener, f"{base}/api/applications")
            _, summary_res = _req(opener, f"{base}/api/summary")

            records = list_res["records"]
            (output_dir / "api-records.json").write_text(
                json.dumps(list_res, indent=2) + "\n", encoding="utf-8"
            )
            (output_dir / "audit-summary.json").write_text(
                json.dumps(summary_res, indent=2) + "\n", encoding="utf-8"
            )

            csv_fields = [
                "application_id",
                "role",
                "status",
                "submitted_date",
                "reviewer_role",
                "source",
                "candidate_visibility_label",
                "recruiter_state_label",
                "reviewer_can_transition",
                "is_terminal",
                "allowed_next_statuses",
                "date_format_status",
                "validation_status",
                "validation_notes",
            ]
            with (output_dir / "api-records.csv").open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=csv_fields)
                writer.writeheader()
                for rec in records:
                    row = {k: rec.get(k, "") for k in csv_fields}
                    row["allowed_next_statuses"] = "|".join(rec.get("allowed_next_statuses", []))
                    writer.writerow(row)

            # Capture representative live HTTP responses using synthetic APPLICATION-9001
            samples = []
            st, body = _req(opener, f"{base}/health")
            samples.append({"step": "Health check", "request": "GET /health", "http_status": st, "response": body})

            st, body = _req(opener, f"{base}/api/applications?status=pending&reviewer_role=recruiter")
            samples.append({
                "step": "List filtered applications",
                "request": "GET /api/applications?status=pending&reviewer_role=recruiter",
                "http_status": st,
                "response": {"total": body["total"], "count": body["count"], "first_record": body["records"][0]},
            })

            create_payload = {
                "application_id": "APPLICATION-9001",
                "role": "requester",
                "status": "pending",
                "submitted_date": "2026-12-29T10:00:00Z",
                "reviewer_role": "recruiter",
            }
            st, body = _req(opener, f"{base}/api/applications", method="POST", body=create_payload)
            samples.append({
                "step": "Create synthetic application",
                "request": "POST /api/applications",
                "payload": create_payload,
                "http_status": st,
                "response": body,
            })

            st, body = _req(
                opener,
                f"{base}/api/applications/APPLICATION-9001/status",
                method="PATCH",
                body={"status": "open", "acting_reviewer_role": "viewer"},
            )
            samples.append({
                "step": "Denied status update by viewer (RBAC)",
                "request": "PATCH /api/applications/APPLICATION-9001/status",
                "payload": {"status": "open", "acting_reviewer_role": "viewer"},
                "http_status": st,
                "response": {"allowed": body["allowed"], "code": body["code"], "reason": body["reason"]},
            })

            st, body = _req(
                opener,
                f"{base}/api/applications/APPLICATION-9001/status",
                method="PATCH",
                body={"status": "open", "acting_reviewer_role": "recruiter"},
            )
            samples.append({
                "step": "Allowed status update (pending -> open)",
                "request": "PATCH /api/applications/APPLICATION-9001/status",
                "payload": {"status": "open", "acting_reviewer_role": "recruiter"},
                "http_status": st,
                "response": {"allowed": body["allowed"], "code": body["code"], "reason": body["reason"], "to_status": body["to_status"]},
            })

            st, body = _req(
                opener,
                f"{base}/api/applications/APPLICATION-9001/status",
                method="PATCH",
                body={"status": "closed", "acting_reviewer_role": "recruiter"},
            )
            samples.append({
                "step": "Allowed status update (open -> closed)",
                "request": "PATCH /api/applications/APPLICATION-9001/status",
                "payload": {"status": "closed", "acting_reviewer_role": "recruiter"},
                "http_status": st,
                "response": {"allowed": body["allowed"], "code": body["code"], "reason": body["reason"], "to_status": body["to_status"]},
            })

            st, body = _req(
                opener,
                f"{base}/api/applications/APPLICATION-9001/status",
                method="PATCH",
                body={"status": "open", "acting_reviewer_role": "recruiter"},
            )
            samples.append({
                "step": "Denied update from terminal closed state",
                "request": "PATCH /api/applications/APPLICATION-9001/status",
                "payload": {"status": "open", "acting_reviewer_role": "recruiter"},
                "http_status": st,
                "response": {"allowed": body["allowed"], "code": body["code"], "reason": body["reason"]},
            })

            st, body = _req(opener, f"{base}/api/applications/APPLICATION-9001/history")
            samples.append({
                "step": "Audit status history",
                "request": "GET /api/applications/APPLICATION-9001/history",
                "http_status": st,
                "response": body,
            })

            (output_dir / "api-responses-sample.json").write_text(
                json.dumps({"dataset_label": "synthetic-api-sample-transcript", "samples": samples}, indent=2) + "\n",
                encoding="utf-8",
            )
        finally:
            server.shutdown()
            server.server_close()

    print("Exported output/api-records.csv, api-records.json, audit-summary.json, api-responses-sample.json")


if __name__ == "__main__":
    export_all()
