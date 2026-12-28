# SWYNEX – Recruitment Portal (Integrated Task 01 Workflow + Task 02 Application API)

A unified, zero-dependency recruitment workflow portal combining:
- **Task 01 — Design Candidate Workflow:** Interactive `pending → open → closed` SVG state machine, dual Candidate/Recruiter lenses, permission matrix, ER schema, and CLI workflow engine.
- **Task 02 — Build Application API:** Live SQLite-backed REST API (`GET`, `POST`, `PATCH`) with synthetic record creation, filtering, RBAC enforcement, audit history, and OpenAPI 3.0.3 spec.

**Data Notice:** All 24 supplied records (`APPLICATION-0001`–`APPLICATION-0024`) and synthetic API examples (`APPLICATION-9001`–`9003`) are fictional practice data with zero PII, passwords, or API keys.

---

## 1. Original-to-Output Workflow

```mermaid
flowchart LR
    A["input/practice-data.csv\n(24 rows, 5 fields — Unmodified)"] --> B["src/workflow_engine.py\n(Task 01 CLI Mapper)"]
    A --> C["src/db.py\n(Idempotent SQLite Seed)"]
    D["input/data-dictionary.csv\n(Field & Unit Rules)"] --> B
    D --> E["src/validation.py\n(API Rules & RBAC)"]
    F["data/synthetic-examples.json\n(Labeled Synthetic Demos)"] --> G["src/api_server.py\n(REST Create / List / Status)"]
    C --> G
    E --> G
    B --> H["output/workflow-output.*\noutput/audit-summary.json"]
    G --> I["output/api-records.*\noutput/api-responses-sample.json"]
    G --> J["index.html\n(Unified Portal UI on :8080)"]
    B --> K["validation/validation-results.csv\n(Workflow T01–T04)"]
    G --> L["validation/api-validation-results.csv\n(API T01–T06)"]
```

### Seeded Audit Summary (Unmodified `input/practice-data.csv`)

| Metric | Breakdown |
|---|---|
| Total Records | **24** (`source = "supplied_csv"`) |
| Status (`status`) | `pending`: **10** · `open`: **9** · `closed`: **5** |
| Application Role (`role`) | `owner`: **10** · `agent`: **8** · `requester`: **6** |
| Reviewer Role (`reviewer_role`) | `recruiter`: **15** · `viewer`: **9** |
| Date Format Check | `PLACEHOLDER_SYNTHETIC`: **24** (`WARN_NON_ISO_PLACEHOLDER`: **24**) |
| Transition Eligibility | `True`: **12** · `False`: **12** (9 `viewer` + 3 `recruiter` already `closed`) |

---

## 2. Integrated REST API Endpoints

OpenAPI 3.0.3 contract: [`openapi.json`](openapi.json) (`GET /api/openapi.json`).

| Method | Endpoint | Purpose | Codes |
|---|---|---|---|
| `GET` | `/health` | Service health & live SQLite record count | `200` |
| `GET` | `/api/summary` | Live aggregate counts from SQLite | `200` |
| `GET` | `/api/applications` | **List** & filter (`?status=&role=&reviewer_role=&q=&limit=&offset=`) | `200`, `400` |
| `POST` | `/api/applications` | **Create** synthetic record (`?strict_iso=true` optional) | `201`, `400`, `409` |
| `GET` | `/api/applications/{id}` | Single record + persisted `status_history` | `200`, `404` |
| `PATCH` / `POST` | `/api/applications/{id}/status` | **Update status** (persists to SQLite; RBAC enforced) | `200`, `400`, `403`, `404`, `409` |
| `GET` | `/api/applications/{id}/history` | Persisted audit trail from SQLite | `200`, `404` |
| `GET` | `/api/records` | Backwards-compatible live list endpoint (Task 01) | `200` |
| `POST` | `/api/transition` | Backwards-compatible transition endpoint (now persists to SQLite) | `200`, `403` |

---

## 3. Workflow & Permission Rules

- **Supplied Statuses Only:** `pending`, `open`, `closed`.
- **Role Separation:** Application `role` (`owner`, `agent`, `requester`) is distinct from `reviewer_role` (`recruiter`, `viewer`).
- **Permitted Transitions:** `pending → open`, `pending → closed`, `open → closed` (by `recruiter` only).
- **Blocked Transitions:**
  - `viewer` mutation → `403 Forbidden` (`UNAUTHORIZED_VIEWER_READ_ONLY`)
  - `closed → any state` → `409 Conflict` (`TERMINAL_STATE_CLOSED`)
  - `open → pending` / same-state → `409 Conflict` (`PROHIBITED_TRANSITION`)

---

## 4. Combined Validation Evidence (**10 / 10 PASS**)

Run both suites together:

```powershell
py -m unittest -v tests/test_workflow.py tests/test_api.py
```

```text
Ran 10 tests in 3.952s

OK
```

- **Task 01 Workflow Tests (`T01`–`T04`):** [`validation/validation-results.csv`](validation/validation-results.csv) & [`validation/test-evidence.log`](validation/test-evidence.log) — `4/4 PASS`
- **Task 02 API HTTP Tests (`T01`–`T06`):** [`validation/api-validation-results.csv`](validation/api-validation-results.csv) & [`validation/api-test-evidence.log`](validation/api-test-evidence.log) — `6/6 PASS`

---

## 5. How to Run Locally

```powershell
# 1. Start the unified portal & REST API on http://127.0.0.1:8080/
py start_local.py

#    (verify all 9 local file + API endpoint checks and exit)
py start_local.py --check

# 2. Regenerate CLI & API outputs
py src/workflow_engine.py --input input/practice-data.csv --output-dir output
py src/export_outputs.py

# 3. Run all 10 validation tests
py -m unittest -v tests/test_workflow.py tests/test_api.py
```

---

## 6. Key Files

| Path | Role |
|---|---|
| `input/` | Unmodified supplied CSV/JSON inputs |
| `data/synthetic-examples.json` | Clearly labeled synthetic API create/status presets (`APPLICATION-9001`–`9003`) |
| `src/workflow_engine.py` | Task 01 CLI workflow & validation engine |
| `src/db.py`, `src/validation.py`, `src/api_server.py` | Task 02 SQLite storage, RBAC rules, and unified REST server |
| `src/export_outputs.py` | Reproducible API output & transcript exporter |
| `index.html` | Unified offline UI (Overview, Candidate Workflow with SQLite history, Applications with Create form, Data Schema + OpenAPI, Combined Validation, Docs) |
| `openapi.json` | OpenAPI 3.0.3 API specification |
| `workflow/`, `schema/`, `work/` | Task 01 specs, JSON Schema, and initial assumptions |
| `output/` | Generated CSV/JSON outputs and audit summaries |
| `tests/`, `validation/` | Combined `T01`–`T04` + `T01`–`T06` automated tests and evidence logs |

---

## 7. Assumptions & Limitations

- Placeholder `submitted_date` labels (`Submitted Date 1`–`5`) are preserved verbatim and flagged `PLACEHOLDER_SYNTHETIC` rather than fabricated timestamps (strict rejection available via `?strict_iso=true`).
- No real authentication accounts exist in the supplied data; `acting_reviewer_role` is passed explicitly in request payloads to demonstrate server-side RBAC.
- Local sandbox environment (`127.0.0.1`); original `input/practice-data.csv` is never modified (all mutations persist inside `data/applications.db`).
