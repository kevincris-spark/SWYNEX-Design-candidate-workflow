# SWYNEX — Design Candidate Workflow (CURRICULUM V2 / TASK 01)

**Simulated Recruitment Portal Project**  
**Data Notice:** All records, identifiers (`APPLICATION-0001`–`APPLICATION-0024`), and test fixtures (`APPLICATION-9001`–`APPLICATION-9005`) in this repository are **synthetic / fictional practice data**. No real candidate/customer records, PII, credentials, or API keys are included.

---

## 1. Repository Structure

| Path | Purpose | Status |
|---|---|---|
| [`input/practice-data.csv`](input/practice-data.csv) | Original supplied practice dataset (24 records, 5 fields) | **Unmodified** |
| [`input/practice-data.json`](input/practice-data.json) | Original supplied JSON representation (24 records) | **Unmodified** |
| [`input/data-dictionary.csv`](input/data-dictionary.csv) | Original supplied field definitions & units | **Unmodified** |
| [`input/validation-template.csv`](input/validation-template.csv) | Original supplied validation template (`T01`–`T03`) | **Unmodified** |
| [`work/working-copy.csv`](work/working-copy.csv) | Initial working copy created prior to processing | Working baseline |
| [`work/initial-assumptions.md`](work/initial-assumptions.md) | Documented field inventory, units, and assumptions recorded before edits | Documentation |
| [`workflow/candidate-recruiter-workflow.md`](workflow/candidate-recruiter-workflow.md) | Candidate & recruiter state mapping, Mermaid diagram, and transition permissions matrix | **Deliverable: Workflow** |
| [`schema/application-schema.json`](schema/application-schema.json) | JSON Schema (Draft 2020-12) for raw input, enriched output, and transition audit events | **Deliverable: Schema** |
| [`src/workflow_engine.py`](src/workflow_engine.py) | Local Python workflow & validation engine | Reproducible script |
| [`src/server.py`](src/server.py) | Localhost HTTP server for interactive portal UI | Local UI server |
| [`web/index.html`](web/index.html) | Browser UI for state table, transition tester, and live validator | Local UI frontend |
| [`output/workflow-output.csv`](output/workflow-output.csv) | Enriched working output CSV (all 24 records mapped to candidate/recruiter states) | **Deliverable: Output** |
| [`output/workflow-output.json`](output/workflow-output.json) | Enriched working output JSON with derived state & permission metadata | **Deliverable: Output** |
| [`output/audit-summary.json`](output/audit-summary.json) | Aggregate counts across statuses, roles, reviewer permissions, and date checks | **Deliverable: Output** |
| [`tests/test_workflow.py`](tests/test_workflow.py) | Automated validation test suite (`T01`–`T05`) | Validation tests |
| [`validation/validation-results.csv`](validation/validation-results.csv) | Completed validation table (expected, observed, pass/fail, evidence) | **Deliverable: Evidence** |
| [`validation/test-evidence.log`](validation/test-evidence.log) | Observed `unittest` execution log | **Deliverable: Evidence** |

---

## 2. Tools & Environment

- **Runtime:** Python 3.14 (standard library only: `argparse`, `csv`, `json`, `re`, `dataclasses`, `datetime`, `pathlib`, `unittest` — zero external dependencies).
- **Environment:** Local sandboxed workspace; no external APIs, databases, or production systems accessed.

---

## 3. Original-to-Output Workflow & Short Explanation of Changes

1. **Preserve Original Inputs:** `input/practice-data.csv`, `input/practice-data.json`, `input/data-dictionary.csv`, and `input/validation-template.csv` are stored untouched in `input/`.
2. **Record Baseline & Assumptions First:** Created `work/working-copy.csv` and documented all 5 fields (`application_id`, `role`, `status`, `submitted_date`, `reviewer_role`), observed counts, and unit discrepancies in `work/initial-assumptions.md`.
3. **Map States & Transition Permissions:** Defined synchronized Candidate and Recruiter states across core (`pending`, `open`, `closed`) and extended (`draft`, `interview`, `offer`, `withdrawn`, `rejected`, `hired`) stages with an explicit RBAC matrix (`requester`, `agent`, `owner`, `recruiter`, `viewer`).
4. **Generate Working Output Without Silent Replacement:** Running `src/workflow_engine.py` preserves every original field value verbatim and appends derived workflow columns (`workflow_stage`, `candidate_state`, `recruiter_state`, `reviewer_can_transition`, `is_terminal`, `allowed_submitter_transitions`, `allowed_reviewer_transitions`, `date_format_status`, `validation_status`, `validation_notes`).
   - Specifically, because `data-dictionary.csv` documents `submitted_date` as `ISO date/time` while `practice-data.csv` contains placeholder strings (`Submitted Date 1`–`Submitted Date 5`), the values are **not** silently overwritten with guessed timestamps; instead they are preserved and flagged as `PLACEHOLDER_SYNTHETIC` / `WARN_NON_ISO_PLACEHOLDER` (and rejected in `--strict-iso` mode).

---

## 4. Assumptions & Limitations

- **Placeholder Dates:** Practice records use `"Submitted Date 1"`–`"Submitted Date 5"` instead of ISO-8601 timestamps. Strict ISO enforcement is controlled via `--strict-iso` so both practice-compatibility auditing and strict constraint testing are supported.
- **Reviewer Read-Only Guard (`viewer`):** 9 of 24 practice records have `reviewer_role = viewer` (4 `pending`, 3 `open`, 2 `closed`). Per RBAC rules, `viewer` has zero transition permissions (`reviewer_can_transition = False`) until reassigned to a `recruiter`.
- **Terminal State Immutability:** `closed` (and extended `hired`, `rejected`, `withdrawn`) cannot transition backward in-place; re-applications require a new `application_id`.
- **Simulated Scope:** No persistent database or authentication server is included; transition rules operate deterministically on in-memory records and CSV/JSON files.

---

## 5. How to Reproduce

From the repository root (`SWYNEX-Design-candidate-workflow`):

```powershell
# 1. Regenerate working outputs from the original practice CSV
py src/workflow_engine.py --input input/practice-data.csv --output-dir output

# 2. Run all validation test cases (T01-T05)
py -m unittest -v tests/test_workflow.py

# 3. Optional: Launch the interactive localhost portal (http://localhost:8000/)
py src/server.py --port 8000
```

On Linux/macOS, replace `py` with `python3`.

---

## 6. Observed Results & Validation Summary

- **Practice Batch (`input/practice-data.csv`):** 24/24 records processed (`pending`: 10, `open`: 9, `closed`: 5; `owner`: 10, `agent`: 8, `requester`: 6; `recruiter`: 15, `viewer`: 9; `reviewer_can_transition=True`: 12, `False`: 12).
- **Validation Suite (`tests/test_workflow.py`):** 5/5 tests passed (`T01` Normal input, `T02` Missing/empty input, `T03` Constraint violation, `T04` Candidate self-approval prevention, `T05` Duplicate ID rejection). Full evidence is recorded in [`validation/validation-results.csv`](validation/validation-results.csv) and [`validation/test-evidence.log`](validation/test-evidence.log).

---

## 7. Submission Checklist Verification

- [x] **Workflow and schema:** [`workflow/candidate-recruiter-workflow.md`](workflow/candidate-recruiter-workflow.md) and [`schema/application-schema.json`](schema/application-schema.json).
- [x] **Working files open successfully; input and output files identifiable:** Separated under `input/`, `work/`, and `output/`.
- [x] **README/report describes tools, steps, assumptions, and limitations:** Documented above and in [`work/initial-assumptions.md`](work/initial-assumptions.md).
- [x] **Map candidate and recruiter states with transition permissions:** Implemented in spec, schema, and `src/workflow_engine.py`.
- [x] **At least three validation cases include expected result, observed result, and evidence:** 5 cases (`T01`–`T05`) in [`validation/validation-results.csv`](validation/validation-results.csv).
- [x] **Submission hygiene:** Zero credentials, zero PII, all sample data labeled synthetic.
