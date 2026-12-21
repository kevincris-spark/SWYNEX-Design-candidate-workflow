"""Place this file next to index.html and run py start_local.py."""
import argparse
import json
import sys
import threading
import webbrowser
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from src.serve_task01 import PROJECT_ROOT, QuietHandler

SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import workflow_engine as we  # noqa: E402


class WorkflowHandler(QuietHandler):
    """Serves static files plus live POST /api/transition backed by workflow_engine.py."""

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route == "/api/records":
            out_path = Path(PROJECT_ROOT) / "output" / "workflow-output.json"
            data = json.loads(out_path.read_text(encoding="utf-8"))
            self._send_json(200, data)
            return
        super().do_GET()

    def do_POST(self):
        route = self.path.split("?", 1)[0]
        if route != "/api/transition":
            self._send_json(404, {"error": "Not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            record = {
                "application_id": str(payload.get("application_id", "")),
                "role": str(payload.get("role", "requester")),
                "status": str(payload.get("from_status", "")).lower(),
                "submitted_date": str(payload.get("submitted_date", "Submitted Date 1")),
                "reviewer_role": str(payload.get("reviewer_role", "recruiter")).lower(),
            }
            res = we.attempt_transition(
                record,
                acting_reviewer_role=str(payload.get("acting_reviewer_role", "")).lower(),
                target_status=str(payload.get("target_status", "")).lower(),
            )
            allowed = res["decision"] == "ALLOWED"
            self._send_json(
                200 if allowed else 403,
                {
                    "allowed": allowed,
                    "code": res["code"],
                    "reason": res["reason"],
                    "application_id": res["application_id"],
                    "from_status": res["from_status"],
                    "to_status": res["to_status"],
                },
            )
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


def verify(url):
    client = build_opener(ProxyHandler({}))
    for path in (
        "index.html",
        "input/practice-data.csv",
        "input/data-dictionary.csv",
        "input/validation-template.csv",
        "README.md",
    ):
        with client.open(url + path, timeout=5) as response:
            if response.status != 200 or not response.read().strip():
                raise RuntimeError("Missing or empty file: " + path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Test local files and exit")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0, help="Port to bind (0 for auto)")
    args = parser.parse_args()
    handler = partial(WorkflowHandler, directory=str(PROJECT_ROOT))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            verify(url)
            print("All 5 local files passed.", url, flush=True)
            if args.check:
                return
            print("Keep this terminal open. Press Ctrl+C to stop.", flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            while worker.is_alive():
                worker.join(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
