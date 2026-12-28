"""Zero-dependency HTTP REST API server for SWYNEX Task 02: Build Application API.

Endpoints:
  GET    /health
  GET    /api/applications[?status=&role=&reviewer_role=&q=&limit=&offset=]
  POST   /api/applications[?strict_iso=true]
  GET    /api/applications/{application_id}
  PATCH  /api/applications/{application_id}/status
  POST   /api/applications/{application_id}/status
  GET    /api/applications/{application_id}/history
  GET    /api/summary
  GET    /api/openapi.json
  GET    /validation/validation-results.csv
  GET    /input/*
  GET    /  -> Interactive API Explorer (web/index.html)
"""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .db import ApplicationDB, DEFAULT_CSV_PATH, DEFAULT_DB_PATH, PROJECT_ROOT
from . import workflow_engine as we
from .validation import (
    VALID_APPLICATION_ROLES,
    VALID_REVIEWER_ROLES,
    VALID_STATUSES,
    evaluate_status_change,
)

APP_DETAIL_RE = re.compile(r"^/api/applications/([^/]+)$")
APP_STATUS_RE = re.compile(r"^/api/applications/([^/]+)/status$")
APP_HISTORY_RE = re.compile(r"^/api/applications/([^/]+)/history$")

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}


class ApplicationAPIHandler(BaseHTTPRequestHandler):
    """REST API handler backed by ApplicationDB (injected via class attribute)."""

    db: ApplicationDB
    project_root: Path = PROJECT_ROOT

    def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover
        print(f"{self.address_string()} - {fmt % args}", flush=True)

    def _set_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._set_cors()
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_json(404, {"error": "Not found", "path": path.name})
            return
        body = path.read_bytes()
        ctype = MIME_TYPES.get(path.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self._set_cors()
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> tuple[bool, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return False, "Invalid Content-Length header"
        if length <= 0:
            return False, "Empty request body; expected JSON object"
        raw = self.rfile.read(length)
        try:
            return True, json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return False, f"Invalid JSON payload: {exc}"

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._set_cors()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path
        qs = parse_qs(parsed.query)

        if route in ("/", "/index.html"):
            root_index = self.project_root / "index.html"
            if root_index.exists():
                self._send_file(root_index)
            else:
                self._send_file(self.project_root / "web" / "index.html")
            return

        if route == "/api/records":
            records, total = self.db.list_applications()
            self._send_json(
                200,
                {
                    "dataset_label": "synthetic-practice-dataset",
                    "total": total,
                    "records": records,
                },
            )
            return

        if route == "/health":
            _, total = self.db.list_applications()
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "swynex-application-api",
                    "dataset_label": "synthetic-practice-dataset",
                    "total_records": total,
                },
            )
            return

        if route == "/api/openapi.json":
            self._send_file(self.project_root / "openapi.json")
            return

        if route == "/api/summary":
            self._send_json(200, self.db.get_summary())
            return

        if route == "/api/applications":
            status = (qs.get("status", [None])[0] or "").strip().lower() or None
            role = (qs.get("role", [None])[0] or "").strip().lower() or None
            reviewer_role = (qs.get("reviewer_role", [None])[0] or "").strip().lower() or None
            q = (qs.get("q", [None])[0] or "").strip() or None

            if status and status not in VALID_STATUSES:
                self._send_json(
                    400,
                    {
                        "error": f"Invalid status filter {status!r}",
                        "code": "INVALID_FILTER",
                        "allowed": sorted(VALID_STATUSES),
                    },
                )
                return
            if role and role not in VALID_APPLICATION_ROLES:
                self._send_json(
                    400,
                    {
                        "error": f"Invalid role filter {role!r}",
                        "code": "INVALID_FILTER",
                        "allowed": sorted(VALID_APPLICATION_ROLES),
                    },
                )
                return
            if reviewer_role and reviewer_role not in VALID_REVIEWER_ROLES:
                self._send_json(
                    400,
                    {
                        "error": f"Invalid reviewer_role filter {reviewer_role!r}",
                        "code": "INVALID_FILTER",
                        "allowed": sorted(VALID_REVIEWER_ROLES),
                    },
                )
                return

            limit: int | None = None
            offset = 0
            if "limit" in qs:
                try:
                    limit = max(1, min(200, int(qs["limit"][0])))
                except ValueError:
                    self._send_json(400, {"error": "Invalid limit parameter", "code": "INVALID_FILTER"})
                    return
            if "offset" in qs:
                try:
                    offset = max(0, int(qs["offset"][0]))
                except ValueError:
                    self._send_json(400, {"error": "Invalid offset parameter", "code": "INVALID_FILTER"})
                    return

            records, total = self.db.list_applications(
                status=status,
                role=role,
                reviewer_role=reviewer_role,
                q=q,
                limit=limit,
                offset=offset,
            )
            self._send_json(
                200,
                {
                    "dataset_label": "synthetic-practice-dataset",
                    "total": total,
                    "count": len(records),
                    "filters": {
                        "status": status,
                        "role": role,
                        "reviewer_role": reviewer_role,
                        "q": q,
                        "limit": limit,
                        "offset": offset,
                    },
                    "records": records,
                },
            )
            return

        m_hist = APP_HISTORY_RE.match(route)
        if m_hist:
            app_id = unquote(m_hist.group(1))
            if not self.db.get_application(app_id):
                self._send_json(404, {"error": f"Application {app_id!r} not found", "code": "NOT_FOUND"})
                return
            self._send_json(
                200,
                {"application_id": app_id, "history": self.db.get_history(app_id)},
            )
            return

        m_detail = APP_DETAIL_RE.match(route)
        if m_detail:
            app_id = unquote(m_detail.group(1))
            rec = self.db.get_application(app_id)
            if not rec:
                self._send_json(404, {"error": f"Application {app_id!r} not found", "code": "NOT_FOUND"})
                return
            self._send_json(
                200,
                {"record": rec, "history": self.db.get_history(app_id)},
            )
            return

        # Safely serve read-only repo deliverables (input/, validation/, output/, data/synthetic-examples.json, README.md)
        rel = route.lstrip("/")
        allowed_prefixes = ("input/", "validation/", "output/")
        if rel in ("README.md", "openapi.json", "data/synthetic-examples.json") or rel.startswith(allowed_prefixes):
            candidate = (self.project_root / rel).resolve()
            if str(candidate).startswith(str(self.project_root.resolve())):
                self._send_file(candidate)
                return

        self._send_json(404, {"error": "Endpoint not found", "path": route})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path
        qs = parse_qs(parsed.query)

        if route == "/api/transition":
            ok, payload = self._read_json_body()
            if not ok or not isinstance(payload, dict):
                self._send_json(400, {"error": payload if not ok else "JSON object expected", "code": "INVALID_JSON"})
                return
            app_id = str(payload.get("application_id", "")).strip()
            existing = self.db.get_application(app_id) if app_id else None
            record = existing or {
                "application_id": app_id,
                "role": str(payload.get("role", "requester")),
                "status": str(payload.get("from_status", "")).lower(),
                "submitted_date": str(payload.get("submitted_date", "Submitted Date 1")),
                "reviewer_role": str(payload.get("reviewer_role", "recruiter")).lower(),
            }
            target = str(payload.get("target_status", payload.get("status", ""))).lower()
            actor = str(payload.get("acting_reviewer_role", "")).lower()
            res = we.attempt_transition(
                record,
                acting_reviewer_role=actor,
                target_status=target,
            )
            allowed = res["decision"] == "ALLOWED"
            updated_rec = res["record"]
            if allowed and existing:
                updated_rec = self.db.update_status(
                    app_id,
                    from_status=existing["status"],
                    to_status=target,
                    acting_reviewer_role=actor,
                    code=res["code"],
                    reason=res["reason"],
                )
            self._send_json(
                200 if allowed else 403,
                {
                    "allowed": allowed,
                    "code": res["code"],
                    "reason": res["reason"],
                    "application_id": res["application_id"],
                    "from_status": res["from_status"],
                    "to_status": res["to_status"],
                    "persisted": bool(allowed and existing),
                    "record": updated_rec,
                },
            )
            return

        if route == "/api/applications":
            ok, payload = self._read_json_body()
            if not ok:
                self._send_json(400, {"error": payload, "code": "INVALID_JSON"})
                return
            strict_iso = (qs.get("strict_iso", ["false"])[0] or "").lower() in ("1", "true", "yes")
            _, status_code, _, body = self.db.create_application(payload, strict_iso=strict_iso)
            self._send_json(status_code, body)
            return

        m_status = APP_STATUS_RE.match(route)
        if m_status:
            self._handle_status_update(unquote(m_status.group(1)))
            return

        self._send_json(404, {"error": "Endpoint not found", "path": route})

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        m_status = APP_STATUS_RE.match(parsed.path)
        if m_status:
            self._handle_status_update(unquote(m_status.group(1)))
            return
        self._send_json(404, {"error": "Endpoint not found", "path": parsed.path})

    def _handle_status_update(self, app_id: str) -> None:
        ok, payload = self._read_json_body()
        if not ok:
            self._send_json(400, {"error": payload, "code": "INVALID_JSON"})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "JSON object expected", "code": "INVALID_JSON"})
            return

        record = self.db.get_application(app_id)
        if not record:
            self._send_json(404, {"error": f"Application {app_id!r} not found", "code": "NOT_FOUND"})
            return

        target_status = payload.get("status", payload.get("target_status", ""))
        acting_role = payload.get("acting_reviewer_role", "")

        allowed, http_code, code, reason = evaluate_status_change(
            application_id=app_id,
            current_status=record["status"],
            target_status=target_status,
            acting_reviewer_role=acting_role,
        )
        if not allowed:
            self._send_json(
                http_code,
                {
                    "allowed": False,
                    "code": code,
                    "reason": reason,
                    "application_id": app_id,
                    "from_status": record["status"],
                    "to_status": str(target_status).strip().lower(),
                    "acting_reviewer_role": str(acting_role).strip().lower(),
                    "record": record,
                },
            )
            return

        updated = self.db.update_status(
            app_id,
            from_status=record["status"],
            to_status=str(target_status).strip().lower(),
            acting_reviewer_role=str(acting_role).strip().lower(),
            code=code,
            reason=reason,
        )
        self._send_json(
            200,
            {
                "allowed": True,
                "code": code,
                "reason": reason,
                "application_id": app_id,
                "from_status": record["status"],
                "to_status": updated["status"],
                "acting_reviewer_role": str(acting_role).strip().lower(),
                "record": updated,
            },
        )


def make_server(
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    db_path: Path = DEFAULT_DB_PATH,
    seed_csv: Path = DEFAULT_CSV_PATH,
    project_root: Path = PROJECT_ROOT,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer bound to host:port."""
    db = ApplicationDB(db_path=db_path, seed_csv=seed_csv)

    class BoundHandler(ApplicationAPIHandler):
        pass

    BoundHandler.db = db
    BoundHandler.project_root = project_root
    return ThreadingHTTPServer((host, port), BoundHandler)
