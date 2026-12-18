# Candidate & Recruiter Workflow Specification (TASK 01)

**Project:** SWYNEX – Recruitment Portal (Simulated Practice Case)  
**Scope:** Task 01 — Design Candidate Workflow  
**Schema Reference:** [`schema/application-schema.json`](../schema/application-schema.json)

---

## 1. Proposed Application States (Actual CSV Statuses Only)

All records in `input/practice-data.csv` use strictly three status values (`pending`, `open`, `closed`). No additional application statuses are silently introduced.

| Status (`status`) | State Description (Proposed Workflow Assumption) | Candidate-Facing Visibility (Read-Only) | Recruiter-Facing State | Terminal? | Practice Count |
|---|---|---|---|---|---|
| `pending` | Application is awaiting review. Initial application state. | Submitted — Awaiting Review | Intake Queue (Ready for Recruiter Review) | No | **10** |
| `open` | Application is active and being processed. Recruiter can continue managing it. | Under Review — Active | Active Screening / Processing | No | **9** |
| `closed` | Application processing is complete. No further status changes are permitted. | Processing Complete (Final) | Archived / Closed | **Yes** | **5** |

---

## 2. Lifecycle Diagram

```mermaid
stateDiagram-v2
    [*] --> pending: Initial application state
    pending --> open: Recruiter (Begin processing)
    pending --> closed: Recruiter (Close before opening)
    open --> closed: Recruiter (Complete processing)
    closed --> [*]: Terminal state (No further changes permitted)
```

---

## 3. Proposed State Transition Rules

| Current State | Next State | Permission | Rule Summary |
|---|---|---|---|
| `Pending` | `Open` | **Recruiter** | Permitted when `reviewer_role == "recruiter"`. |
| `Pending` | `Closed` | **Recruiter** | Permitted when `reviewer_role == "recruiter"`. |
| `Open` | `Closed` | **Recruiter** | Permitted when `reviewer_role == "recruiter"`. |
| `Closed` | `Any state` | **Not permitted** | `Closed` is a terminal state; all transitions are prohibited. |

Prohibited transitions (enforced by validation):
- `Open → Pending` (no backward transition to initial intake state).
- `Closed → Pending` or `Closed → Open` (terminal state lock).
- Any status mutation by `Viewer` (read-only reviewer role) or by candidate-facing visibility views.

---

## 4. Role Separation & Permission Matrix

### Separate Fields in `practice-data.csv`
1. **Application `role` (Submitter/Record Context — NOT a reviewer permission):**
   - `owner` (10 records)
   - `agent` (8 records)
   - `requester` (6 records)
2. **Reviewer `reviewer_role` (Controls Workflow Permissions):**
   - `recruiter` (15 records)
   - `viewer` (9 records)

### Reviewer Permission Matrix (Proposed Simulation Rules)

| Operation | Recruiter | Viewer |
|---|---|---|
| View application | **Yes** | **Yes** |
| Review application | **Yes** | **No** |
| Change application status | **Yes** | **No** |
| Close application | **Yes** | **No** |

### Candidate-Facing Status Visibility (Design Assumption)
Because `practice-data.csv` does not include candidate login credentials or account IDs, no candidate accounts are invented. In the simulated portal design, candidate-facing visibility exposes read-only status labels (`Awaiting Review`, `Active / Under Review`, `Processing Complete`) without permitting candidates to modify recruiter-controlled `status` values.
