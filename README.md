# SWYNEX – Recruitment Portal (Task 01: Design Candidate Workflow)

**Scope:** Strictly **Task 01 (Design Candidate Workflow)** of the SWYNEX Full Stack Development Internship. Tasks 2, 3, and 4 (backend API integration, full recruiter portal, and deployment) are intentionally out of scope.  
**Data Notice:** All records (`APPLICATION-0001`–`APPLICATION-0024`) and synthetic validation fixtures (`APPLICATION-9XXX`) are fictional practice data with zero PII or credentials.

---

## 1. Repository Structure

| Path | Purpose | Status |
|---|---|---|
| [`input/practice-data.csv`](input/practice-data.csv) | Original supplied practice dataset (24 records, 5 fields) | **Unmodified** |
| [`input/practice-data.json`](input/practice-data.json) | Original supplied JSON representation | **Unmodified** |
| [`input/data-dictionary.csv`](input/data-dictionary.csv) | Original supplied field definitions & units | **Unmodified** |
| [`input/validation-template.csv`](input/validation-template.csv) | Original supplied validation template (`T01`–`T03`) | **Unmodified** |
| [`work/working-copy.csv`](work/working-copy.csv) | Initial working copy created prior to processing | Working baseline |
| [`work/initial-assumptions.md`](work/initial-assumptions.md) | Documented field inventory, units, and assumptions | Documentation |
| [`workflow/candidate-recruiter-workflow.md`](workflow/candidate-recruiter-workflow.md) | Task 01 state definitions (`Pending → Open → Closed`) and permission matrix | **Deliverable: Workflow** |
| [`schema/application-schema.json`](schema/application-schema.json) | JSON Schema (Draft 2020-12) for supplied fields & proposed extensions | **Deliverable: Schema** |
| [`src/workflow_engine.py`](src/workflow_engine.py) | Python CLI workflow & validation engine | Reproducible CLI |
| [`output/workflow-output.csv`](output/workflow-output.csv) | Processed working output CSV (24 records mapped) | **Deliverable: Output** |
| [`output/workflow-output.json`](output/workflow-output.json) | Processed working output JSON | **Deliverable: Output** |
| [`output/audit-summary.json`](output/audit-summary.json) | Aggregate counts across statuses, roles, and date checks | **Deliverable: Output** |
| [`index.html`](index.html) | Task 01 React + Tailwind + Lucide frontend prototype (local CSV parsing, Light/Dark mode) | **Interactive UI** |
| [`start_local.py`](start_local.py) | Local launcher with file health checks (auto-picks a free port) | Local launcher |
| [`src/serve_task01.py`](src/serve_task01.py) | Minimal static HTTP server handler for local preview | Local preview server |
| [`tests/test_workflow.py`](tests/test_workflow.py) | Automated validation tests (`T01`–`T04`) | Validation tests |
| [`validation/validation-results.csv`](validation/validation-results.csv) | Recorded CLI validation results (`T01`–`T04`) | **Deliverable: Evidence** |
| [`validation/test-evidence.log`](validation/test-evidence.log) | Executed `unittest` verification log | **Deliverable: Evidence** |

---

## 2. Workflow & Permission Rules (Proposed Task 01 Design)

- **Supplied Statuses (`practice-data.csv`):** `Pending` (10), `Open` (9), `Closed` (5). No extra statuses are silently introduced.
- **Permitted Transitions:**
  - `Pending → Open` — **Recruiter**
  - `Pending → Closed` — **Recruiter**
  - `Open → Closed` — **Recruiter**
  - `Closed → Any state` — **Not permitted** (`Closed` is terminal)
- **Role Separation:**
  - **`reviewer_role`** (`recruiter`, `viewer`) governs workflow permissions (`Recruiter`: View, Review, Change status, Close; `Viewer`: View only).
  - **Application `role`** (`owner`, `agent`, `requester`) is preserved separately and not confused with reviewer permissions.
- **No Silent Value Modification:** `submitted_date` placeholder strings (`Submitted Date 1`–`5`) are preserved verbatim and flagged `PLACEHOLDER_SYNTHETIC`.

---

## 3. How to Run Locally

```powershell
# 1. Recommended: verify all 5 local files and open the frontend on a free port
py start_local.py

#    (check files only without opening a browser)
py start_local.py --check

#    (or run on a fixed port: http://localhost:8000/)
py src/serve_task01.py --port 8000

# 2. Regenerate CLI workflow outputs
py src/workflow_engine.py --input input/practice-data.csv --output-dir output

# 3. Run automated validation tests
py -m unittest -v tests/test_workflow.py
```

---

## 4. Assumptions & Limitations

- **Proposed Workflow Assumptions:** State descriptions (`Pending`, `Open`, `Closed`), transition rules, and `Recruiter`/`Viewer` permissions are proposed Task 01 definitions documented for simulation.
- **Candidate Visibility:** Since `practice-data.csv` contains no candidate login accounts, candidate-facing visibility is modeled as read-only status tracking without inventing candidate credentials.
- **Scope Boundary:** This deliverable implements Task 01 only (no Task 2 API, Task 3 recruiter dashboard, or Task 4 deployment).

---

## 5. Submission Checklist Verification

- [x] **Workflow and schema:** [`workflow/candidate-recruiter-workflow.md`](workflow/candidate-recruiter-workflow.md) and [`schema/application-schema.json`](schema/application-schema.json).
- [x] **Working files open successfully; input and output files identifiable:** Separated under `input/`, `work/`, and `output/`.
- [x] **README/report describes tools, steps, assumptions, and limitations:** Documented above and in [`work/initial-assumptions.md`](work/initial-assumptions.md).
- [x] **Map candidate and recruiter states with transition permissions:** Demonstrated in specs, CLI engine, and interactive Task 01 UI (`index.html`).
- [x] **At least three validation cases include expected, observed, and evidence:** Recorded in [`validation/validation-results.csv`](validation/validation-results.csv) and [`validation/test-evidence.log`](validation/test-evidence.log).
- [x] **Submission hygiene:** Zero secrets, zero real PII, all sample data labeled synthetic.
