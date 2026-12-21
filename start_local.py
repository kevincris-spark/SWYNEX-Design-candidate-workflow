"""Place this file next to index.html and run py start_local.py."""
import argparse
import threading
import webbrowser
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.request import build_opener, ProxyHandler
from src.serve_task01 import QuietHandler, PROJECT_ROOT


def verify(url):
    client = build_opener(ProxyHandler({}))
    for path in ("index.html", "input/practice-data.csv", "input/data-dictionary.csv",
                 "input/validation-template.csv", "README.md"):
        with client.open(url + path, timeout=5) as response:
            if response.status != 200 or not response.read().strip():
                raise RuntimeError("Missing or empty file: " + path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Test local files and exit")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    handler = partial(QuietHandler, directory=str(PROJECT_ROOT))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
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
