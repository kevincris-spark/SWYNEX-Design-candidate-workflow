"""Launch unified SWYNEX Portal (Task 01 Workflow + Task 02 Application API)."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.api_server import make_server  # noqa: E402


def verify(url: str) -> None:
    client = build_opener(ProxyHandler({}))
    required_paths = (
        "index.html",
        "input/practice-data.csv",
        "input/data-dictionary.csv",
        "input/validation-template.csv",
        "README.md",
        "health",
        "api/applications",
        "api/summary",
        "api/openapi.json",
    )
    for path in required_paths:
        with client.open(url + path, timeout=5) as response:
            if response.status != 200 or not response.read().strip():
                raise RuntimeError("Missing or empty endpoint/file: " + path)
    with client.open(url + "health", timeout=5) as response:
        data = json.loads(response.read().decode("utf-8"))
        if data.get("status") != "ok":
            raise RuntimeError(f"Unexpected /health response: {data}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Start unified SWYNEX Workflow & Application API portal.")
    parser.add_argument("--check", action="store_true", help="Verify local files & API endpoints and exit")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8080, help="Port to bind (0 for auto)")
    args = parser.parse_args()

    server = make_server("127.0.0.1", args.port)
    url = f"http://127.0.0.1:{server.server_port}/"
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        verify(url)
        print(f"All 9 portal & API checks passed. {url}", flush=True)
        if args.check:
            return 0
        print("Keep this terminal open. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        while worker.is_alive():
            worker.join(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
