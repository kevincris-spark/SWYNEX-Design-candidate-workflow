# SWYNEX | HR & Recruitment Management Portal (CURRICULUM V2 / TASK 01)

**Simulated Recruitment Portal — Full-Stack Application & Workflow Design**  
**Data Notice:** All records (`APPLICATION-0001`–`APPLICATION-0024`), user accounts (`recruiter_admin`, `audit_viewer`, `candidate_*`), and test fixtures (`APPLICATION-9XXX`) are **synthetic / fictional practice data**. No real candidate/customer records, PII, credentials, or API keys are included.

---

## 1. Architecture & Repository Structure

- **Backend:** Python **FastAPI** + **SQLite** REST API ([`backend/main.py`](backend/main.py), [`backend/database.py`](backend/database.py))
- **Frontend:** **React 18 + Tailwind CSS + Lucide Icons + Chart.js** ([`frontend/index.html`](frontend/index.html))
- **Core Workflow Engine (CLI):** Python standard-library engine ([`src/workflow_engine.py`](src/workflow_engine.py))

| Path | Purpose | Status |
|---|---|---|
| [`input/practice-data.csv`](input/practice-data.csv) | Original supplied practice dataset (24 records, 5 fields) | **Unmodified** |
| [`input/practice-data.json`](input/practice-data.json) | Original supplied JSON representation | **Unmodified** |
| [`input/data-dictionary.csv`](input/data-dictionary.csv) | Original supplied field definitions & units | **Unmodified** |
| [`input/validation-template.csv`](input/validation-template.csv) | Original supplied validation template (`T01`–`T03`) | **Unmodified** |
| [`work/working-copy.csv`](work/working-copy.csv) | Initial working copy created prior to processing | Working baseline |
| [`work/initial-assumptions.md`](work/initial-assumptions.md) | Documented field inventory, units, and input assumptions | Documentation |
| [`workflow/candidate-recruiter-workflow.md`](workflow/candidate-recruiter-workflow.md) | Candidate & recruiter state mapping, diagram, and permissions matrix | **Deliverable: Workflow** |
| [`schema/application-schema.json`](schema/application-schema.json) | JSON Schema (Draft 2020-12) for input/output records | **Deliverable: Schema** |
| [`schema/database-schema.sql`](schema/database-schema.sql) | Relational SQLite DDL (6 tables with PKs, FKs, CHECK constraints) | **Deliverable: DB Schema** |
| [`schema/database-erd.md`](schema/database-erd.md) | Relational database design documentation | **Deliverable: DB Docs** |
| [`backend/database.py`](backend/database.py) | SQLite schema initializer and deterministic CSV seeder | Backend DB |
| [`backend/main.py`](backend/main.py) | FastAPI REST endpoints with server-side RBAC enforcement | Backend API |
| [`frontend/index.html`](frontend/index.html) | Responsive HR & Recruitment SaaS frontend (Light & Dark modes) | Frontend UI |
| [`src/workflow_engine.py`](src/workflow_engine.py) | Standalone CLI workflow engine & validator | Reproducible CLI |
| [`output/workflow-output.csv`](output/workflow-output.csv) | Processed working output CSV (24 records enriched) | **Deliverable: Output** |
| [`output/workflow-output.json`](output/workflow-output.json) | Processed working output JSON | **Deliverable: Output** |
| [`output/audit-summary.json`](output/audit-summary.json) | Aggregate counts across statuses, roles, and date checks | **Deliverable: Output** |
| [`tests/test_workflow.py`](tests/test_workflow.py) | Unit tests for workflow engine & CSV rules (`T01`–`T05`) | Unit tests |
| [`tests/test_api.py`](tests/test_api.py) | End-to-end FastAPI + SQLite API & RBAC integration tests | API tests |
| [`validation/validation-results.csv`](validation/validation-results.csv) | Recorded CLI validation results (`T01`–`T05`) | **Deliverable: Evidence** |
| [`validation/test-evidence.log`](validation/test-evidence.log) | Executed `unittest` verification log | **Deliverable: Evidence** |

---

## 2. Workflow, RBAC & Data Preservation Rules

- **Lifecycle States:** `Pending` → `Open` → `Closed` (`Closed` is strictly terminal and immutable).
- **Permitted Transitions:** `Pending → Open`, `Pending → Closed`, `Open → Closed` (enforced in SQLite `workflow_transitions` and FastAPI).
- **Role Separation:**
  - Application `role` (`owner`, `agent`, `requester`) describes the submitter classification from `practice-data.csv`.
  - Portal / `reviewer_role` (`recruiter`, `viewer`, plus synthetic `candidate` demo view) controls authorization.
  - **Backend Enforcement:** `viewer` and `candidate` accounts receive `HTTP 403` from FastAPI on any status transition attempt, with `DENIED` logged to `application_status_history`.
- **No Silent Modification:** Placeholder `submitted_date` strings (`Submitted Date 1`–`5`) are preserved verbatim alongside a `date_format_status = PLACEHOLDER_SYNTHETIC` flag.
- **Validation Discipline:** In the live portal database, `validation_results` seeds `T01`–`T03` as `PENDING` until explicitly executed or recorded with observed evidence.

---

## 3. Setup & How to Run

### Run the Full-Stack Portal (FastAPI + SQLite + React UI)

```powershell
# 1. Create virtual environment and install dependencies
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Start the FastAPI server (auto-initializes swynex_portal.db from input/*.csv)
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open **`http://localhost:8000/`** in your browser (or inspect API docs at `http://localhost:8000/docs`).

### Run CLI Output Generation & All Automated Tests

```powershell
# Regenerate CLI working outputs
py src/workflow_engine.py --input input/practice-data.csv --output-dir output

# Run workflow unit tests + FastAPI integration tests
.\.venv\Scripts\python.exe -m unittest -v tests/test_workflow.py tests/test_api.py
```

---

## 4. Assumptions & Limitations

- **Synthetic Ownership Mapping:** Because `practice-data.csv` does not include candidate account IDs, synthetic candidate logins (`candidate_requester`, `candidate_agent`, `candidate_owner`) map to the CSV `role` column to demonstrate applicant-scoped tracking.
- **Placeholder Dates:** `submitted_date` values (`Submitted Date 1`–`5`) are retained verbatim rather than converted to guessed timestamps.
- **Sandbox Scope:** Local SQLite database (`swynex_portal.db`) for simulated internship demonstration; no external auth provider or production credentials.

---

## 5. Submission Checklist Verification

- [x] **Workflow and schema:** [`workflow/candidate-recruiter-workflow.md`](workflow/candidate-recruiter-workflow.md), [`schema/application-schema.json`](schema/application-schema.json), [`schema/database-schema.sql`](schema/database-schema.sql).
- [x] **Working files open successfully; input and output files identifiable:** Separated under `input/`, `work/`, and `output/`.
- [x] **README/report describes tools, steps, assumptions, and limitations:** Documented above and in [`work/initial-assumptions.md`](work/initial-assumptions.md).
- [x] **Map candidate and recruiter states with transition permissions:** Enforced in FastAPI + SQLite and visualized in the Candidate Workflow & Role Management pages.
- [x] **At least three validation cases include expected result, observed result, and evidence:** Recorded in [`validation/validation-results.csv`](validation/validation-results.csv) and executable live in the Validation & Testing page.
- [x] **Submission hygiene:** Zero passwords, API keys, or real PII; all sample data labeled synthetic.
