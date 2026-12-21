# Initial Work File & Input Assumptions

**Project:** Simulated Recruitment Portal — Design Candidate Workflow (CURRICULUM V2 / TASK 01)  
**Data Classification:** Synthetic / fictional practice data only (no PII, no credentials)  
**Original Input:** [`input/practice-data.csv`](../input/practice-data.csv) (24 records, 5 fields)  
**Working Copy:** [`work/working-copy.csv`](./working-copy.csv) (verbatim working baseline before processing)

---

## 1. Observed Input Inventory

Inspection of `input/practice-data.csv` and `input/data-dictionary.csv` confirms:

- **Record count:** 24 unique records (`APPLICATION-0001` through `APPLICATION-0024`).
- **Field count:** 5 required columns in exact order:
  1. `application_id`
  2. `role`
  3. `status`
  4. `submitted_date`
  5. `reviewer_role`
- **Observed categorical distributions:**
  - `role`: `owner` (10), `agent` (8), `requester` (6)
  - `status`: `pending` (10), `open` (9), `closed` (5)
  - `submitted_date`: `Submitted Date 1` (5), `Submitted Date 2` (5), `Submitted Date 3` (5), `Submitted Date 4` (5), `Submitted Date 5` (4)
  - `reviewer_role`: `recruiter` (15), `viewer` (9)
- **Missing values:** 0 empty cells observed in the 24 supplied records.

---

## 2. Field & Unit Documentation (`data-dictionary.csv`)

| Field | Example in Dictionary | Documented Meaning / Unit | Observed Practice Values | Handling Rule |
|---|---|---|---|---|
| `application_id` | `APPLICATION-0001` | Synthetic identifier; preserve as text | `APPLICATION-0001` .. `APPLICATION-0024` | Preserve exact text string (`^APPLICATION-\d{4}$`); primary key; must be unique and non-empty. |
| `role` | `owner` | Role; fictional practice value | `owner`, `agent`, `requester` | Maps to submitter/applicant-side actor role. Cannot be empty; must belong to documented enum. |
| `status` | `pending` | Status; fictional practice value | `pending`, `open`, `closed` | Maps to portal workflow state (`pending` -> `intake_queue`, `open` -> `active_screening`, `closed` -> `archived_closed`). |
| `submitted_date` | `Submitted Date 1` | `ISO date/time` | `Submitted Date 1` .. `Submitted Date 5` | **Important discrepancy documented below.** Preserve original value; do not silently overwrite or invent timestamps. |
| `reviewer_role` | `recruiter` | Reviewer role; fictional practice value | `recruiter`, `viewer` | Determines review and state-transition authority (`recruiter` = can transition; `viewer` = read-only). |

---

## 3. Recorded Input Assumptions (Before Any Changes)

1. **No Silent Replacement of Missing or Non-Conforming Values:**
   - `data-dictionary.csv` documents `submitted_date` as `ISO date/time`, whereas `practice-data.csv` stores fictional placeholder labels (`Submitted Date 1` through `Submitted Date 5`).
   - Rather than silently rewriting `"Submitted Date 1"` into guessed calendar dates, the original `submitted_date` value is preserved verbatim, and the workflow engine emits an explicit `date_format_status` flag (`PLACEHOLDER_SYNTHETIC` vs `VALID_ISO_8601` vs `MISSING` vs `INVALID_FORMAT`).
   - In **strict schema validation mode**, non-ISO `submitted_date` values are rejected as constraint violations. In **practice-compatibility ingestion mode**, placeholders are flagged transparently in the output so all 24 supplied practice records can still be mapped into the workflow.

2. **Role Semantics in the Recruitment Portal:**
   - `requester`: Candidate / primary applicant submitting an application (can submit from `draft` -> `pending`, or withdraw from active non-terminal states to `withdrawn`/`closed`).
   - `agent`: Authorized recruiting agent / representative acting on behalf of a candidate (can submit from `draft` -> `pending`, or withdraw on candidate's behalf).
   - `owner`: Application owner / lead coordinator (can submit `draft` -> `pending` and close/cancel own draft/pending record, or coordinate with recruiter).
   - `recruiter`: Assigned reviewer with full review-stage transition authority (`pending` -> `open`, `open` -> `interview`, `interview` -> `offer`, `offer` -> `hired`, or reject/close -> `rejected`/`closed`).
   - `viewer`: Read-only observer (e.g., hiring panel member or auditor). Has **zero** state-transition permissions (`can_review_transition = false`). Any transition attempted by a `viewer` is rejected with `UNAUTHORIZED_ROLE`.

3. **State Mapping & Terminal Immutability:**
   - The three supplied `status` values (`pending`, `open`, `closed`) represent the core portal summary states and map 1:1 to candidate-facing and recruiter-facing workflow states.
   - `closed` (along with extended terminal states `hired`, `rejected`, `withdrawn`) is terminal: records in `closed` cannot transition back to `pending` or `open` in-place; a new `application_id` must be created if a candidate reapplies.

4. **Environment & Hygiene:**
   - All processing runs locally via Python standard library (`csv`, `json`, `re`, `datetime`, `unittest`) with no external network calls, credentials, or real personal data.
