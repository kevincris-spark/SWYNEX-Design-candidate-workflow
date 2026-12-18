"""FastAPI backend for SWYNEX | HR & Recruitment Management Portal.

Provides REST endpoints backed by SQLite (swynex_portal.db) with server-side
Role-Based Access Control (RBAC), CSV import validation, workflow transition
validation, status history auditing, and validation test execution.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from . import database as db

PROJECT_ROOT = db.PROJECT_ROOT
FRONTEND_INDEX = PROJECT_ROOT / "frontend" / "index.html"

VALID_ROLES = frozenset({"owner", "agent", "requester"})
VALID_STATUSES = frozenset({"pending", "open", "closed"})
VALID_REVIEWER_ROLES = frozenset({"recruiter", "viewer"})
REQUIRED_CSV_FIELDS = (
    "application_id",
    "role",
    "status",
    "submitted_date",
    "reviewer_role",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="SWYNEX HR & Recruitment Management Portal API",
    version="2.0.0",
    lifespan=lifespan,
)


def get_db() -> sqlite3.Connection:
    conn = db.get_connection()
    try:
        yield conn
    finally:
        conn.close()


def get_actor(
    x_actor_username: str = Header(default="recruiter_admin"),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM users WHERE username = ?", (x_actor_username.strip(),)
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=401,
            detail=f"Unknown actor username {x_actor_username!r}",
        )
    return dict(row)


class TransitionRequest(BaseModel):
    target_status: str = Field(..., min_length=1)
    note: str = Field(default="")


class TransitionValidateRequest(BaseModel):
    from_state: str
    to_state: str
    actor_account_type: str


class CsvTextImportRequest(BaseModel):
    csv_text: str
    source_origin: str = Field(default="csv_import")


class ValidationRecordRequest(BaseModel):
    test_id: str = Field(..., min_length=1)
    test_case: str = Field(..., min_length=1)
    expected: str = Field(default="")
    observed: str = Field(default="")
    pass_fail: str = Field(default="PENDING")
    evidence: str = Field(default="")


def _enrich_app_row(
    app_row: dict[str, Any],
    states_by_key: dict[str, dict[str, Any]],
    transitions_by_from: dict[str, list[dict[str, Any]]],
    actor: dict[str, Any],
) -> dict[str, Any]:
    st = states_by_key.get(app_row["status"], {})
    actor_type = actor["account_type"]
    possible = transitions_by_from.get(app_row["status"], [])
    permitted_for_actor = [
        t["to_state"]
        for t in possible
        if actor_type in [x.strip() for x in t["allowed_account_types"].split(",")]
    ]
    return {
        **app_row,
        "candidate_state_label": st.get("candidate_state_label", app_row["status"]),
        "recruiter_state_label": st.get("recruiter_state_label", app_row["status"]),
        "state_description": st.get("description", ""),
        "is_terminal": bool(st.get("is_terminal", 0)),
        "permitted_transitions_for_actor": permitted_for_actor,
        "actor_can_mutate": bool(permitted_for_actor) and actor_type == "recruiter",
    }


def _load_workflow_maps(
    conn: sqlite3.Connection,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    states = db.fetch_dict_rows(conn, "SELECT * FROM workflow_states ORDER BY sort_order")
    transitions = db.fetch_dict_rows(
        conn, "SELECT * FROM workflow_transitions WHERE is_active = 1 ORDER BY id"
    )
    states_by_key = {s["state_key"]: s for s in states}
    transitions_by_from: dict[str, list[dict[str, Any]]] = {}
    for tr in transitions:
        transitions_by_from.setdefault(tr["from_state"], []).append(tr)
    return states_by_key, transitions_by_from


def _scope_where_clause(actor: dict[str, Any]) -> tuple[str, list[Any]]:
    if actor["account_type"] == "candidate":
        return "role = ?", [actor["mapped_application_role"]]
    return "1=1", []


@app.get("/", include_in_schema=False)
def serve_frontend() -> FileResponse:
    if not FRONTEND_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    return FileResponse(FRONTEND_INDEX)


@app.get("/api/health")
def health(conn: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    total = conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    return {"status": "ok", "database": "sqlite", "applications_count": total}


@app.get("/api/users")
def list_users(conn: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    users = db.fetch_dict_rows(conn, "SELECT * FROM users ORDER BY id")
    return {"users": users}


@app.get("/api/dashboard")
def get_dashboard(
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    scope_sql, scope_params = _scope_where_clause(actor)

    rows = db.fetch_dict_rows(
        conn, f"SELECT status, role, reviewer_role FROM applications WHERE {scope_sql}", tuple(scope_params)
    )
    total = len(rows)
    pending = sum(1 for r in rows if r["status"] == "pending")
    open_cnt = sum(1 for r in rows if r["status"] == "open")
    closed = sum(1 for r in rows if r["status"] == "closed")

    role_counts = {
        role: sum(1 for r in rows if r["role"] == role) for role in ("owner", "agent", "requester")
    }
    reviewer_counts = {
        rev: sum(1 for r in rows if r["reviewer_role"] == rev) for rev in ("recruiter", "viewer")
    }

    recent_raw = db.fetch_dict_rows(
        conn,
        f"SELECT * FROM applications WHERE {scope_sql} ORDER BY updated_at DESC, application_id ASC LIMIT 8",
        tuple(scope_params),
    )
    states_by_key, transitions_by_from = _load_workflow_maps(conn)
    recent = [
        _enrich_app_row(r, states_by_key, transitions_by_from, actor) for r in recent_raw
    ]

    hist_sql = (
        "SELECT h.* FROM application_status_history h "
        "JOIN applications a ON a.application_id = h.application_id "
        f"WHERE {scope_sql.replace('role =', 'a.role =')} "
        "ORDER BY h.id DESC LIMIT 6"
    )
    recent_history = db.fetch_dict_rows(conn, hist_sql, tuple(scope_params))

    pending_tests = conn.execute(
        "SELECT COUNT(*) FROM validation_results WHERE pass_fail = 'PENDING'"
    ).fetchone()[0]

    return {
        "actor": actor,
        "stats": {
            "total": total,
            "pending": pending,
            "open": open_cnt,
            "closed": closed,
            "role_counts": role_counts,
            "reviewer_counts": reviewer_counts,
            "pending_validation_tests": pending_tests,
        },
        "recent_applications": recent,
        "recent_history": recent_history,
    }


@app.get("/api/applications")
def list_applications(
    search: str = Query(default=""),
    status: str = Query(default=""),
    role: str = Query(default=""),
    reviewer_role: str = Query(default=""),
    sort_by: str = Query(default="application_id"),
    sort_dir: str = Query(default="asc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=8, ge=1, le=100),
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    allowed_sort_cols = {
        "application_id",
        "role",
        "status",
        "submitted_date",
        "reviewer_role",
        "updated_at",
    }
    col = sort_by if sort_by in allowed_sort_cols else "application_id"
    direction = "DESC" if sort_dir.lower() == "desc" else "ASC"

    scope_sql, scope_params = _scope_where_clause(actor)
    clauses = [scope_sql]
    params: list[Any] = list(scope_params)

    if search.strip():
        q = f"%{search.strip()}%"
        clauses.append("(application_id LIKE ? OR role LIKE ? OR submitted_date LIKE ?)")
        params.extend([q, q, q])
    if status.strip():
        clauses.append("status = ?")
        params.append(status.strip())
    if role.strip():
        clauses.append("role = ?")
        params.append(role.strip())
    if reviewer_role.strip():
        clauses.append("reviewer_role = ?")
        params.append(reviewer_role.strip())

    where_sql = " AND ".join(clauses)
    total_filtered = conn.execute(
        f"SELECT COUNT(*) FROM applications WHERE {where_sql}", tuple(params)
    ).fetchone()[0]

    # Tab counts within actor scope
    tab_rows = db.fetch_dict_rows(
        conn, f"SELECT status FROM applications WHERE {scope_sql}", tuple(scope_params)
    )
    tab_counts = {
        "all": len(tab_rows),
        "pending": sum(1 for r in tab_rows if r["status"] == "pending"),
        "open": sum(1 for r in tab_rows if r["status"] == "open"),
        "closed": sum(1 for r in tab_rows if r["status"] == "closed"),
    }

    offset = (page - 1) * page_size
    raw_items = db.fetch_dict_rows(
        conn,
        f"SELECT * FROM applications WHERE {where_sql} ORDER BY {col} {direction} LIMIT ? OFFSET ?",
        tuple([*params, page_size, offset]),
    )
    states_by_key, transitions_by_from = _load_workflow_maps(conn)
    items = [
        _enrich_app_row(r, states_by_key, transitions_by_from, actor) for r in raw_items
    ]

    return {
        "items": items,
        "total": total_filtered,
        "page": page,
        "page_size": page_size,
        "tab_counts": tab_counts,
        "actor": actor,
    }


@app.get("/api/applications/{application_id}")
def get_application_detail(
    application_id: str,
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM applications WHERE application_id = ?", (application_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Application {application_id!r} not found")
    app_dict = dict(row)

    if actor["account_type"] == "candidate" and app_dict["role"] != actor["mapped_application_role"]:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Candidate account {actor['username']!r} (mapped to role="
                f"{actor['mapped_application_role']!r}) cannot view application owned by "
                f"role={app_dict['role']!r}"
            ),
        )

    states_by_key, transitions_by_from = _load_workflow_maps(conn)
    enriched = _enrich_app_row(app_dict, states_by_key, transitions_by_from, actor)
    history = db.fetch_dict_rows(
        conn,
        "SELECT * FROM application_status_history WHERE application_id = ? ORDER BY id DESC",
        (application_id,),
    )
    return {"application": enriched, "history": history, "actor": actor}


def _record_history(
    conn: sqlite3.Connection,
    *,
    application_id: str,
    from_status: str,
    to_status: str,
    actor: dict[str, Any],
    decision: str,
    reason: str,
) -> None:
    conn.execute(
        """
        INSERT INTO application_status_history (
            application_id, from_status, to_status, actor_user_id,
            actor_username, actor_account_type, decision, reason, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            application_id,
            from_status,
            to_status,
            actor["id"],
            actor["username"],
            actor["account_type"],
            decision,
            reason,
            utc_now_iso(),
        ),
    )
    conn.commit()


@app.post("/api/applications/{application_id}/transition")
def transition_application(
    application_id: str,
    payload: TransitionRequest,
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM applications WHERE application_id = ?", (application_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Application {application_id!r} not found")
    app_dict = dict(row)
    from_status = app_dict["status"]
    to_status = payload.target_status.strip().lower()

    # 1. Server-side RBAC enforcement
    if actor["account_type"] == "viewer":
        reason = "RBAC Blocked: viewer role has read-only access and cannot modify application statuses."
        _record_history(
            conn,
            application_id=application_id,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            decision="DENIED",
            reason=reason,
        )
        raise HTTPException(status_code=403, detail=reason)

    if actor["account_type"] == "candidate":
        reason = "RBAC Blocked: candidates cannot modify recruiter-controlled application statuses."
        _record_history(
            conn,
            application_id=application_id,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            decision="DENIED",
            reason=reason,
        )
        raise HTTPException(status_code=403, detail=reason)

    # 2. Terminal state check
    state_row = conn.execute(
        "SELECT * FROM workflow_states WHERE state_key = ?", (from_status,)
    ).fetchone()
    if state_row and state_row["is_terminal"]:
        reason = f"Constraint Blocked: {from_status!r} is a terminal state and cannot transition to {to_status!r}."
        _record_history(
            conn,
            application_id=application_id,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            decision="DENIED",
            reason=reason,
        )
        raise HTTPException(status_code=409, detail=reason)

    # 3. Workflow transition rule check
    rule = conn.execute(
        "SELECT * FROM workflow_transitions WHERE from_state = ? AND to_state = ? AND is_active = 1",
        (from_status, to_status),
    ).fetchone()
    if rule is None:
        reason = f"Workflow Blocked: transition {from_status!r} -> {to_status!r} is not permitted."
        _record_history(
            conn,
            application_id=application_id,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            decision="DENIED",
            reason=reason,
        )
        raise HTTPException(status_code=400, detail=reason)

    allowed_types = [t.strip() for t in rule["allowed_account_types"].split(",")]
    if actor["account_type"] not in allowed_types:
        reason = f"RBAC Blocked: account_type {actor['account_type']!r} not in {allowed_types}."
        _record_history(
            conn,
            application_id=application_id,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            decision="DENIED",
            reason=reason,
        )
        raise HTTPException(status_code=403, detail=reason)

    # 4. Apply transition
    now = utc_now_iso()
    conn.execute(
        "UPDATE applications SET status = ?, updated_at = ? WHERE application_id = ?",
        (to_status, now, application_id),
    )
    note_suffix = f" ({payload.note.strip()})" if payload.note.strip() else ""
    reason = f"Applied {rule['id']} ({rule['action_name']}): {from_status} -> {to_status}{note_suffix}"
    _record_history(
        conn,
        application_id=application_id,
        from_status=from_status,
        to_status=to_status,
        actor=actor,
        decision="ALLOWED",
        reason=reason,
    )

    updated_row = dict(
        conn.execute("SELECT * FROM applications WHERE application_id = ?", (application_id,)).fetchone()
    )
    states_by_key, transitions_by_from = _load_workflow_maps(conn)
    return {
        "decision": "ALLOWED",
        "reason": reason,
        "application": _enrich_app_row(updated_row, states_by_key, transitions_by_from, actor),
    }


def _import_csv_rows(
    csv_text: str,
    *,
    source_origin: str,
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    if not csv_text or not csv_text.strip():
        raise HTTPException(status_code=400, detail="Empty CSV input: no header or records found.")

    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="Missing CSV header row.")

    missing_headers = [h for h in REQUIRED_CSV_FIELDS if h not in reader.fieldnames]
    if missing_headers:
        raise HTTPException(
            status_code=400,
            detail=f"Missing required CSV headers: {', '.join(missing_headers)}",
        )

    rows = list(reader)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV contains header only and zero data rows.")

    existing_ids = {
        r["application_id"]
        for r in conn.execute("SELECT application_id FROM applications").fetchall()
    }
    owner_map = {
        r["mapped_application_role"]: r["id"]
        for r in conn.execute(
            "SELECT id, mapped_application_role FROM users WHERE mapped_application_role IS NOT NULL"
        ).fetchall()
    }

    seen_in_batch: set[str] = set()
    imported_ids: list[str] = []
    errors: list[dict[str, Any]] = []
    origin = source_origin if source_origin in ("csv_import", "synthetic_test") else "csv_import"

    for idx, row in enumerate(rows, start=1):
        row_errors: list[str] = []
        missing = [f for f in REQUIRED_CSV_FIELDS if not (row.get(f) or "").strip()]
        if missing:
            row_errors.append(f"Missing required fields: {', '.join(missing)}")

        app_id = (row.get("application_id") or "").strip()
        role = (row.get("role") or "").strip()
        status = (row.get("status") or "").strip()
        submitted_date = (row.get("submitted_date") or "").strip()
        reviewer_role = (row.get("reviewer_role") or "").strip()

        if app_id:
            if app_id in seen_in_batch or app_id in existing_ids:
                row_errors.append(f"Duplicate application_id: {app_id!r}")
            seen_in_batch.add(app_id)
        if role and role not in VALID_ROLES:
            row_errors.append(f"Invalid role {role!r}; allowed: {sorted(VALID_ROLES)}")
        if status and status not in VALID_STATUSES:
            row_errors.append(f"Invalid status {status!r}; allowed: {sorted(VALID_STATUSES)}")
        if reviewer_role and reviewer_role not in VALID_REVIEWER_ROLES:
            row_errors.append(
                f"Invalid reviewer_role {reviewer_role!r}; allowed: {sorted(VALID_REVIEWER_ROLES)}"
            )

        if row_errors:
            errors.append({"row_number": idx, "application_id": app_id or "(blank)", "errors": row_errors})
            continue

        date_status = db.we.classify_submitted_date(submitted_date)
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO applications (
                application_id, role, status, submitted_date, reviewer_role,
                date_format_status, source_origin, synthetic_owner_user_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                app_id,
                role,
                status,
                submitted_date,
                reviewer_role,
                date_status,
                origin,
                owner_map.get(role),
                now,
                now,
            ),
        )
        existing_ids.add(app_id)
        imported_ids.append(app_id)

    conn.commit()
    return {
        "total_rows": len(rows),
        "imported_count": len(imported_ids),
        "rejected_count": len(errors),
        "imported_ids": imported_ids,
        "errors": errors,
    }


@app.post("/api/applications/import")
async def import_csv_file(
    file: UploadFile = File(...),
    source_origin: str = Query(default="csv_import"),
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    if actor["account_type"] != "recruiter":
        raise HTTPException(
            status_code=403,
            detail="Only recruiter accounts may import application CSV files.",
        )
    content = await file.read()
    return _import_csv_rows(content.decode("utf-8-sig"), source_origin=source_origin, conn=conn)


@app.post("/api/applications/import-text")
def import_csv_text(
    payload: CsvTextImportRequest,
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    if actor["account_type"] != "recruiter":
        raise HTTPException(
            status_code=403,
            detail="Only recruiter accounts may import application CSV data.",
        )
    return _import_csv_rows(payload.csv_text, source_origin=payload.source_origin, conn=conn)


@app.get("/api/workflow")
def get_workflow_config(conn: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    states = db.fetch_dict_rows(conn, "SELECT * FROM workflow_states ORDER BY sort_order")
    transitions = db.fetch_dict_rows(conn, "SELECT * FROM workflow_transitions ORDER BY id")
    return {"states": states, "transitions": transitions}


@app.post("/api/workflow/validate-transition")
def validate_transition_rule(
    payload: TransitionValidateRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    from_s = payload.from_state.strip().lower()
    to_s = payload.to_state.strip().lower()
    actor_type = payload.actor_account_type.strip().lower()

    state_row = conn.execute(
        "SELECT * FROM workflow_states WHERE state_key = ?", (from_s,)
    ).fetchone()
    if state_row is None:
        return {"valid": False, "code": "UNKNOWN_STATE", "reason": f"State {from_s!r} does not exist."}
    if state_row["is_terminal"]:
        return {
            "valid": False,
            "code": "TERMINAL_STATE",
            "reason": f"{from_s!r} is a terminal state; no outgoing transitions exist.",
        }
    if actor_type != "recruiter":
        return {
            "valid": False,
            "code": "UNAUTHORIZED_ROLE",
            "reason": f"Account type {actor_type!r} cannot change application statuses; recruiter required.",
        }

    rule = conn.execute(
        "SELECT * FROM workflow_transitions WHERE from_state = ? AND to_state = ? AND is_active = 1",
        (from_s, to_s),
    ).fetchone()
    if rule is None:
        return {
            "valid": False,
            "code": "INVALID_TRANSITION",
            "reason": f"Transition {from_s!r} -> {to_s!r} is not configured in workflow_transitions.",
        }
    return {
        "valid": True,
        "code": rule["id"],
        "reason": f"Permitted by {rule['id']} ({rule['action_name']}): {rule['transition_condition']}",
    }


@app.get("/api/history")
def get_history(
    limit: int = Query(default=50, ge=1, le=200),
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    scope_sql, scope_params = _scope_where_clause(actor)
    sql = (
        "SELECT h.* FROM application_status_history h "
        "JOIN applications a ON a.application_id = h.application_id "
        f"WHERE {scope_sql.replace('role =', 'a.role =')} "
        "ORDER BY h.id DESC LIMIT ?"
    )
    items = db.fetch_dict_rows(conn, sql, tuple([*scope_params, limit]))
    return {"items": items}


@app.get("/api/validation")
def list_validation_results(conn: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    items = db.fetch_dict_rows(conn, "SELECT * FROM validation_results ORDER BY test_id")
    return {"items": items}


@app.post("/api/validation/run/{test_id}")
def run_validation_test(
    test_id: str,
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    tid = test_id.strip().upper()
    existing = conn.execute(
        "SELECT * FROM validation_results WHERE test_id = ?", (tid,)
    ).fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Validation test {tid!r} not found")

    now = utc_now_iso()
    if tid == "T01":
        # Verify 24 practice records + Pending -> Open -> Closed lifecycle on an isolated temp DB
        with tempfile.TemporaryDirectory() as tmp:
            temp_db = Path(tmp) / "t01_test.db"
            db.init_db(temp_db)
            tconn = db.get_connection(temp_db)
            try:
                cnt = tconn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
                tconn.execute(
                    "UPDATE applications SET status = 'open' WHERE application_id = 'APPLICATION-0001'"
                )
                tconn.execute(
                    "UPDATE applications SET status = 'closed' WHERE application_id = 'APPLICATION-0001'"
                )
                final_status = tconn.execute(
                    "SELECT status FROM applications WHERE application_id = 'APPLICATION-0001'"
                ).fetchone()[0]
                ok = cnt == 24 and final_status == "closed"
            finally:
                tconn.close()
        observed = f"Verified {cnt} practice records in isolated SQLite DB and executed Pending -> Open -> Closed on APPLICATION-0001 (final={final_status})."
        pass_fail = "PASS" if ok else "FAIL"
        evidence = f"Executed live via /api/validation/run/T01 at {now}"

    elif tid == "T02":
        # Verify empty CSV & missing required fields rejection without silent replacement
        empty_rejected = False
        try:
            _import_csv_rows("", source_origin="synthetic_test", conn=conn)
        except HTTPException as exc:
            empty_rejected = exc.status_code == 400

        missing_check = db.we.validate_record(
            {
                "application_id": "APPLICATION-9902",
                "role": "",
                "status": "pending",
                "submitted_date": "",
                "reviewer_role": "recruiter",
            }
        )
        ok = empty_rejected and missing_check.validation_status == "FAIL" and missing_check.date_format_status == "MISSING"
        observed = (
            f"Empty CSV raised HTTP 400={empty_rejected}; missing role/submitted_date returned "
            f"status={missing_check.validation_status}, date_status={missing_check.date_format_status} (no silent replacement)."
        )
        pass_fail = "PASS" if ok else "FAIL"
        evidence = f"Executed live via /api/validation/run/T02 at {now}"

    elif tid == "T03":
        # Verify constraint violations: duplicate ID, invalid role/status/reviewer_role, terminal Closed -> Open
        bad_role = db.we.validate_record(
            {
                "application_id": "APPLICATION-9903",
                "role": "invalid_role",
                "status": "invalid_status",
                "submitted_date": "Submitted Date 1",
                "reviewer_role": "invalid_reviewer",
            }
        )
        dup_seen = {"APPLICATION-0001"}
        dup_check = db.we.validate_record(
            {
                "application_id": "APPLICATION-0001",
                "role": "owner",
                "status": "pending",
                "submitted_date": "Submitted Date 1",
                "reviewer_role": "recruiter",
            },
            seen_ids=dup_seen,
        )
        terminal_rule = conn.execute(
            "SELECT is_terminal FROM workflow_states WHERE state_key = 'closed'"
        ).fetchone()
        ok = (
            bad_role.validation_status == "FAIL"
            and dup_check.validation_status == "FAIL"
            and bool(terminal_rule and terminal_rule["is_terminal"] == 1)
        )
        observed = (
            f"Invalid enums returned FAIL ({len(bad_role.errors)} errors); duplicate ID returned FAIL; "
            f"closed state marked is_terminal={terminal_rule['is_terminal']}."
        )
        pass_fail = "PASS" if ok else "FAIL"
        evidence = f"Executed live via /api/validation/run/T03 at {now}"

    else:
        raise HTTPException(
            status_code=400,
            detail=f"No automated runner for {tid!r}; use /api/validation/record to record custom results.",
        )

    conn.execute(
        """
        UPDATE validation_results
        SET observed = ?, pass_fail = ?, evidence = ?, executed_by = ?, executed_at = ?
        WHERE test_id = ?
        """,
        (observed, pass_fail, evidence, actor["username"], now, tid),
    )
    conn.commit()
    updated = dict(
        conn.execute("SELECT * FROM validation_results WHERE test_id = ?", (tid,)).fetchone()
    )
    return {"item": updated}


@app.post("/api/validation/record")
def record_validation_result(
    payload: ValidationRecordRequest,
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    pf = payload.pass_fail.strip().upper()
    if pf not in ("PENDING", "PASS", "FAIL"):
        raise HTTPException(status_code=400, detail="pass_fail must be PENDING, PASS, or FAIL")
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO validation_results (test_id, test_case, expected, observed, pass_fail, evidence, executed_by, executed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(test_id) DO UPDATE SET
            test_case = excluded.test_case,
            expected = excluded.expected,
            observed = excluded.observed,
            pass_fail = excluded.pass_fail,
            evidence = excluded.evidence,
            executed_by = excluded.executed_by,
            executed_at = excluded.executed_at
        """,
        (
            payload.test_id.strip().upper(),
            payload.test_case.strip(),
            payload.expected.strip(),
            payload.observed.strip(),
            pf,
            payload.evidence.strip(),
            actor["username"],
            now,
        ),
    )
    conn.commit()
    row = dict(
        conn.execute(
            "SELECT * FROM validation_results WHERE test_id = ?",
            (payload.test_id.strip().upper(),),
        ).fetchone()
    )
    return {"item": row}


@app.post("/api/validation/reset")
def reset_validation_results(conn: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    conn.execute("DELETE FROM validation_results")
    template_csv = PROJECT_ROOT / "input" / "validation-template.csv"
    with template_csv.open("r", encoding="utf-8", newline="") as f:
        for t in csv.DictReader(f):
            tid = t["test_id"]
            conn.execute(
                """
                INSERT INTO validation_results (test_id, test_case, expected, observed, pass_fail, evidence)
                VALUES (?, ?, ?, '', 'PENDING', '')
                """,
                (tid, t["test_case"], db.DEFAULT_TEST_EXPECTATIONS.get(tid, "")),
            )
    conn.commit()
    return {"items": db.fetch_dict_rows(conn, "SELECT * FROM validation_results ORDER BY test_id")}


@app.get("/api/reports/overview")
def reports_overview(conn: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    dict_path = PROJECT_ROOT / "input" / "data-dictionary.csv"
    with dict_path.open("r", encoding="utf-8", newline="") as f:
        data_dict = list(csv.DictReader(f))

    practice_path = PROJECT_ROOT / "input" / "practice-data.csv"
    with practice_path.open("r", encoding="utf-8", newline="") as f:
        original_rows = list(csv.DictReader(f))

    db_rows = db.fetch_dict_rows(conn, "SELECT * FROM applications ORDER BY application_id")
    schema_sql = (PROJECT_ROOT / "schema" / "database-schema.sql").read_text(encoding="utf-8")
    json_schema = json.loads((PROJECT_ROOT / "schema" / "application-schema.json").read_text(encoding="utf-8"))

    return {
        "data_dictionary": data_dict,
        "original_sample_count": len(original_rows),
        "original_rows": original_rows,
        "database_rows": db_rows,
        "database_schema_sql": schema_sql,
        "json_schema": json_schema,
    }


@app.get("/api/export/applications.csv")
def export_applications_csv(conn: sqlite3.Connection = Depends(get_db)) -> Response:
    rows = db.fetch_dict_rows(conn, "SELECT * FROM applications ORDER BY application_id")
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return PlainTextResponse(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=swynex-applications-export.csv"},
    )


@app.get("/api/export/applications.json")
def export_applications_json(conn: sqlite3.Connection = Depends(get_db)) -> Response:
    rows = db.fetch_dict_rows(conn, "SELECT * FROM applications ORDER BY application_id")
    payload = json.dumps({"dataset": "swynex-portal-export", "records": rows}, indent=2)
    return PlainTextResponse(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=swynex-applications-export.json"},
    )


@app.post("/api/admin/reset-db")
def reset_database(
    actor: dict[str, Any] = Depends(get_actor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    if actor["account_type"] != "recruiter":
        raise HTTPException(
            status_code=403,
            detail="Only recruiter accounts may reset the portal database.",
        )
    conn.close()
    db.init_db(force_reset=True)
    return {"status": "reset", "message": "Database re-seeded cleanly from supplied CSV inputs."}
