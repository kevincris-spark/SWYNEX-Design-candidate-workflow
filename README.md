# SWYNEX – Recruitment Portal (Candidate Workflow)

A simulated recruitment portal demonstrating candidate/recruiter workflow design, role-based transition rules, schema validation, and reproducible original-to-output processing.

- **Scope:** Strictly **Task 01 — Design Candidate Workflow** (SWYNEX Full Stack Development Internship). Tasks 2, 3, and 4 are intentionally out of scope.
- **Data Notice:** All 24 supplied records (`APPLICATION-0001`–`APPLICATION-0024`) and synthetic test fixtures (`APPLICATION-9XXX`) are fictional practice data with zero PII or credentials.

---

## 1. Original-to-Output Workflow

```mermaid
flowchart LR
    A["input/practice-data.csv\n(24 rows, 5 fields — Unmodified)"] --> B["work/working-copy.csv\n(Baseline Working Copy)"]
    D["input/data-dictionary.csv\n(Field & Unit Definitions)"] --> C["src/workflow_engine.py\n(Validate · Map · Audit)"]
    B --> C
    C --> E["output/workflow-output.csv\noutput/workflow-output.json\n(24 rows, 13 fields)"]
    C --> F["output/audit-summary.json\n(Aggregate Counts)"]
    C --> G["tests/test_workflow.py\n(T01–T04 Automated Tests)"]
    G --> H["validation/validation-results.csv\nvalidation/test-evidence.log"]
    E --> I["start_local.py + index.html\n(Live UI & /api/transition)"]
```

### Real Sample Transformation (`input/` → `output/`)

All 5 original columns are preserved verbatim (`submitted_date` placeholders are **never** silently replaced with guessed timestamps). Eight workflow/audit columns are appended in `output/workflow-output.csv`:

| `application_id` | Original Input (`practice-data.csv`) | Mapped Output (`workflow-output.csv`) | `reviewer_can_transition` | `is_terminal` | `allowed_next_statuses` | `date_format_status` |
|---|---|---|---|---|---|---|
| `APPLICATION-0001` | `owner`, `pending`, `Submitted Date 1`, `recruiter` | Candidate: `Awaiting Review (Initial State)` / Recruiter: `Intake Queue` | `True` | `False` | `closed\|open` | `PLACEHOLDER_SYNTHETIC` |
| `APPLICATION-0002` | `agent`, `pending`, `Submitted Date 2`, `viewer` | Candidate: `Awaiting Review (Initial State)` / Recruiter: `Intake Queue` | `False` | `False` | *(empty — read-only)* | `PLACEHOLDER_SYNTHETIC` |
| `APPLICATION-0004` | `requester`, `closed`, `Submitted Date 4`, `recruiter` | Candidate: `Processing Complete (Final)` / Recruiter: `Archived / Closed` | `False` | `True` | *(empty — terminal)* | `PLACEHOLDER_SYNTHETIC` |

### Aggregate Audit Counts (`output/audit-summary.json`)

| Metric | Breakdown |
|---|---|
| Total Records | **24** (`input/practice-data.csv`) |
| Application Status (`status`) | `pending`: **10** · `open`: **9** · `closed`: **5** |
| Application Role (`role`) | `owner`: **10** · `agent`: **8** · `requester`: **6** |
| Reviewer Role (`reviewer_role`) | `recruiter`: **15** · `viewer`: **9** |
| Transition Eligibility | `True`: **12** · `False`: **12** (9 `viewer` + 3 `recruiter` records already `closed`) |
| Date Format Check | `PLACEHOLDER_SYNTHETIC`: **24** (`WARN_NON_ISO_PLACEHOLDER`: **24**) |

---

## 2. Candidate & Recruiter Workflow Rules

- **Supplied Statuses Only:** `pending`, `open`, `closed` (no extra statuses introduced).
- **Permitted Transitions:**
  - `pending → open` — **Recruiter**
  - `pending → closed` — **Recruiter**
  - `open → closed` — **Recruiter**
  - `closed → any state` — **Not permitted** (`closed` is terminal and immutable)
  - `open → pending` — **Not permitted** (no backward transition)
- **Role Separation:**
  - **`reviewer_role`** (`recruiter`, `viewer`) governs workflow permissions.
  - **Application `role`** (`owner`, `agent`, `requester`) is preserved separately and is never confused with reviewer permissions.

| Operation | Recruiter | Viewer |
|---|---|---|
| View application | Yes | Yes |
| Review application | Yes | No |
| Change application status | Yes | No |
| Close application | Yes | No |

---

## 3. Validation Evidence

Automated validation is executed via `py -m unittest -v tests/test_workflow.py` and recorded in [`validation/validation-results.csv`](validation/validation-results.csv) and [`validation/test-evidence.log`](validation/test-evidence.log).

| ID | Test Case | Expected Result | Observed Result | Status | Evidence |
|---|---|---|---|---|---|
| `T01` | Normal input | Process all 24 supplied records with exact counts; allow `Pending → Open → Closed` by `recruiter` on synthetic `APPLICATION-9001`. | Processed 24 records (`pending: 10`, `open: 9`, `closed: 5`; `recruiter: 15`, `viewer: 9`; `PLACEHOLDER_SYNTHETIC: 24`). Synthetic `APPLICATION-9001` passed strict ISO check and transitioned `Pending → Open → Closed` (`is_terminal=True`). | **PASS** | `output/audit-summary.json`, `output/workflow-output.csv`, `validation/test-evidence.log` |
| `T02` | Missing or empty input | Reject empty CSV with `ValueError`; flag missing `application_id`, `role`, and `submitted_date` as `FAIL` with `date_format_status=MISSING` and zero silent replacement. | Empty CSV raised `ValueError ('Empty input file')`. Missing-field record returned `FAIL`, `date_format_status=MISSING`, blank fields preserved verbatim, `notes='MISSING_REQUIRED_FIELDS: application_id, role, submitted_date'`. | **PASS** | `validation/test-evidence.log`, `tests/test_workflow.py` |
| `T03` | Constraint violation | Deny `viewer` `Pending → Open` (`UNAUTHORIZED_VIEWER_READ_ONLY`), deny `Closed → Open` (`TERMINAL_STATE_CLOSED`), deny `Open → Pending` (`PROHIBITED_TRANSITION`), and fail strict ISO / invalid date checks. | All three invalid transitions returned `DENIED` with expected error codes; strict ISO and invalid date checks returned `FAIL`. | **PASS** | `validation/test-evidence.log`, `tests/test_workflow.py` |
| `T04` | Duplicate ID & invalid enums *(synthetic)* | Reject duplicate `application_id` and invalid `role`, `status`, or `reviewer_role` values as `FAIL`. | Returned `FAIL` with `DUPLICATE_APPLICATION_ID`, `INVALID_ROLE`, `INVALID_STATUS`, and `INVALID_REVIEWER_ROLE`. | **PASS** | `validation/test-evidence.log`, `tests/test_workflow.py` |

### Unit Test Output (`validation/test-evidence.log`)

```text
test_t01_normal_input_and_pending_open_closed_lifecycle ... ok
test_t02_missing_or_empty_input ... ok
test_t03_constraint_violations ... ok
test_t04_duplicate_application_id_and_invalid_enums ... ok

----------------------------------------------------------------------
Ran 4 tests in 0.068s

OK
```

---

## 4. Repository Structure

| Path | Purpose | Status |
|---|---|---|
| [`input/practice-data.csv`](input/practice-data.csv) | Original supplied practice dataset (24 records, 5 fields) | **Unmodified** |
| [`input/practice-data.json`](input/practice-data.json) | Original supplied JSON dataset | **Unmodified** |
| [`input/data-dictionary.csv`](input/data-dictionary.csv) | Original supplied field definitions & units | **Unmodified** |
| [`input/validation-template.csv`](input/validation-template.csv) | Original supplied validation template (`T01`–`T03`) | **Unmodified** |
| [`work/working-copy.csv`](work/working-copy.csv) | Baseline working copy prior to processing | Working copy |
| [`work/initial-assumptions.md`](work/initial-assumptions.md) | Field inventory, unit checks, and assumptions | Documentation |
| [`workflow/candidate-recruiter-workflow.md`](workflow/candidate-recruiter-workflow.md) | State definitions, transition rules, and permission matrix | **Deliverable** |
| [`schema/application-schema.json`](schema/application-schema.json) | JSON Schema (Draft 2020-12) for supplied & proposed fields | **Deliverable** |
| [`src/workflow_engine.py`](src/workflow_engine.py) | Python stdlib CLI workflow & validation engine | Reproducible CLI |
| [`output/workflow-output.csv`](output/workflow-output.csv) | Processed output CSV (24 rows, 13 columns) | **Deliverable** |
| [`output/workflow-output.json`](output/workflow-output.json) | Processed output JSON | **Deliverable** |
| [`output/audit-summary.json`](output/audit-summary.json) | Aggregate counts across statuses, roles, and date flags | **Deliverable** |
| [`index.html`](index.html) | Self-contained offline portal UI (vanilla HTML/CSS/JS + inline SVG, cobalt/teal palette, Light/Dark mode, collapsible `☰` origin-aware sidebar, 6 views) | **Interactive UI** |
| [`start_local.py`](start_local.py) | Local launcher with file checks + `GET /api/records` & `POST /api/transition` | Local server |
| [`src/serve_task01.py`](src/serve_task01.py) | Minimal static HTTP handler used by `start_local.py` | Local server |
| [`tests/test_workflow.py`](tests/test_workflow.py) | Automated validation test suite (`T01`–`T04`) | Validation tests |
| [`validation/validation-results.csv`](validation/validation-results.csv) | Structured validation results table (`T01`–`T04`) | **Evidence** |
| [`validation/test-evidence.log`](validation/test-evidence.log) | Executed `unittest` verification log | **Evidence** |

---

## 5. How to Run Locally

```powershell
# 1. Start the interactive portal (verifies 5 local files + serves /api/records & /api/transition)
py start_local.py

#    (check local files only without opening a browser)
py start_local.py --check

#    (run headless on a fixed port, e.g., http://127.0.0.1:8080/)
py start_local.py --no-browser --port 8080

# 2. Regenerate CLI workflow outputs from input/practice-data.csv
py src/workflow_engine.py --input input/practice-data.csv --output-dir output

# 3. Run automated validation tests
py -m unittest -v tests/test_workflow.py
```

---

## 6. Assumptions & Limitations

- **Proposed Workflow Definitions:** State descriptions (`pending`, `open`, `closed`), transition rules, and `recruiter`/`viewer` permissions are proposed definitions for the simulated portal.
- **Placeholder Dates:** `data-dictionary.csv` specifies `ISO date/time`, while `practice-data.csv` holds `Submitted Date 1`–`5`. Values are preserved verbatim and flagged `PLACEHOLDER_SYNTHETIC` / `WARN_NON_ISO_PLACEHOLDER` instead of fabricating dates.
- **Candidate Visibility:** No candidate login accounts or PII exist in the supplied CSV, so candidate tracking is represented as a read-only lens without inventing credentials.
- **Session Transitions:** Transitions tested in the browser run against the live Python rule engine (`POST /api/transition`) without mutating the original `input/practice-data.csv`.

---

## 7. Submission Checklist

- [x] Workflow design and JSON schema documented (`workflow/`, `schema/`).
- [x] Original inputs (`input/`), working files (`work/`), and generated outputs (`output/`) cleanly separated and intact.
- [x] Original-to-output workflow and aggregate audit counts documented above.
- [x] Interactive offline portal UI (`index.html`) with Light/Dark mode, collapsible `☰` sidebar, animated SVG state machine, dual Candidate/Recruiter lenses, and live `/api/transition`.
- [x] Four validation test cases (`T01`–`T04`) with expected results, observed results, status, and evidence recorded under `validation/`.
- [x] Zero secrets, zero real PII, zero external CDN dependencies.
