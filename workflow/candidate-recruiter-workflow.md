# Candidate & Recruiter Workflow Specification

**Assignment:** Design Candidate Workflow (Simulated Recruitment Portal — CURRICULUM V2 / TASK 01)  
**Input Schema Reference:** [`schema/application-schema.json`](../schema/application-schema.json)

---

## 1. Actor Roles & Authority Model

The portal maps the supplied input fields `role` (submitter-side actor) and `reviewer_role` (reviewer-side actor) to explicit RBAC permissions:

| Dimension | Field Value | Portal Role Category | Transition Authority |
|---|---|---|---|
| Submitter (`role`) | `requester` | Candidate (Primary Applicant) | Can submit (`draft -> pending`), accept extended offer (`offer -> hired`), or withdraw own active application (`-> withdrawn` / `closed`). Cannot advance own review stages. |
| Submitter (`role`) | `agent` | Candidate Representative / Agency | Can submit (`draft -> pending`) and withdraw on candidate's behalf (`-> withdrawn` / `closed`). Cannot advance review stages. |
| Submitter (`role`) | `owner` | Application Owner / Coordinator | Can submit (`draft -> pending`), cancel pre-review (`pending -> closed`), or withdraw (`-> withdrawn` / `closed`). Cannot unilaterally hire without recruiter review. |
| Reviewer (`reviewer_role`) | `recruiter` | Assigned Recruiter | Full review-pipeline transition authority (`pending -> open`, `open -> interview`, `interview -> offer`, `offer -> hired`, and `-> rejected` / `closed`). |
| Reviewer (`reviewer_role`) | `viewer` | Read-Only Observer / Auditor | **Read-only (`can_transition = false`).** Cannot initiate or approve any state transition. |

---

## 2. State Mapping: Portal Status <-> Candidate State <-> Recruiter State

Every record in `practice-data.csv` carries a core portal `status` (`pending`, `open`, `closed`). The workflow maps each core `status` and granular `workflow_stage` into synchronized Candidate and Recruiter views:

| Core Portal `status` | Granular `workflow_stage` | Candidate State (`candidate_state`) | Recruiter State (`recruiter_state`) | Terminal? | Practice Count (`practice-data.csv`) |
|---|---|---|---|---|---|
| `pending` | `draft` | `drafting` | `not_visible` | No | 0 (pre-submission) |
| `pending` | `pending` | `submitted_awaiting_review` | `intake_queue` | No | **10** |
| `open` | `open` | `in_review_active` | `active_screening` | No | **9** |
| `open` | `interview` | `interview_scheduled` | `interview_stage` | No | 0 (extended stage) |
| `open` | `offer` | `offer_extended` | `offer_pending_decision` | No | 0 (extended stage) |
| `closed` | `withdrawn` | `withdrawn_by_candidate` | `closed_candidate_withdrew` | **Yes** | 0 (extended stage) |
| `closed` | `rejected` | `not_selected` | `closed_rejected` | **Yes** | 0 (extended stage) |
| `closed` | `hired` | `offer_accepted_hired` | `closed_hired` | **Yes** | 0 (extended stage) |
| `closed` | `closed` | `application_closed` | `archived_closed` | **Yes** | **5** |

---

## 3. Workflow Diagram

```mermaid
stateDiagram-v2
    [*] --> draft: Create draft (requester / agent / owner)
    draft --> pending: Submit application [requester, agent, owner]

    pending --> open: Start screening [recruiter]
    pending --> closed: Cancel / Close pre-review [recruiter, owner]
    pending --> withdrawn: Withdraw [requester, agent, owner]

    open --> interview: Schedule interview [recruiter]
    open --> rejected: Reject during screening [recruiter]
    open --> closed: Administrative close [recruiter]
    open --> withdrawn: Withdraw [requester, agent, owner]

    interview --> offer: Extend offer [recruiter]
    interview --> rejected: Reject post-interview [recruiter]
    interview --> withdrawn: Withdraw [requester, agent, owner]

    offer --> hired: Accept & confirm hire [requester, recruiter]
    offer --> rejected: Rescind / Decline offer [recruiter]
    offer --> withdrawn: Decline / Withdraw [requester, agent, owner]

    closed --> [*]
    withdrawn --> [*]
    rejected --> [*]
    hired --> [*]
```

---

## 4. Transition Permissions Matrix

| Transition ID | From Stage (`status`) | To Stage (`status`) | Action Name | Allowed Actors | Explicitly Denied Actors | Guard / Precondition |
|---|---|---|---|---|---|---|
| `TR-01` | `draft` (`pending`) | `pending` (`pending`) | `submit_application` | `requester`, `agent`, `owner` | `viewer`, `recruiter` | Valid `application_id`; non-empty `submitted_date` (ISO-8601 in strict mode). |
| `TR-02` | `pending` (`pending`) | `open` (`open`) | `begin_screening` | `recruiter` | `viewer`, `requester`, `agent`, `owner` | `reviewer_role == "recruiter"`. |
| `TR-03` | `pending` (`pending`) | `closed` (`closed`) | `close_pending` | `recruiter`, `owner` | `viewer`, `requester`, `agent` | Reason logged in audit trail. |
| `TR-04` | `pending` (`pending`) | `withdrawn` (`closed`) | `withdraw_application` | `requester`, `agent`, `owner` | `viewer`, `recruiter` | Submitter-side withdrawal before/during review. |
| `TR-05` | `open` (`open`) | `interview` (`open`) | `advance_to_interview` | `recruiter` | `viewer`, `requester`, `agent`, `owner` | `reviewer_role == "recruiter"`. |
| `TR-06` | `open` (`open`) | `rejected` (`closed`) | `reject_application` | `recruiter` | `viewer`, `requester`, `agent`, `owner` | `reviewer_role == "recruiter"`. |
| `TR-07` | `open` (`open`) | `closed` (`closed`) | `close_open` | `recruiter` | `viewer`, `requester`, `agent`, `owner` | `reviewer_role == "recruiter"`. |
| `TR-08` | `open` (`open`) | `withdrawn` (`closed`) | `withdraw_application` | `requester`, `agent`, `owner` | `viewer`, `recruiter` | Candidate/representative withdrawal. |
| `TR-09` | `interview` (`open`) | `offer` (`open`) | `extend_offer` | `recruiter` | `viewer`, `requester`, `agent`, `owner` | `reviewer_role == "recruiter"`. |
| `TR-10` | `interview` (`open`) | `rejected` (`closed`) | `reject_application` | `recruiter` | `viewer`, `requester`, `agent`, `owner` | `reviewer_role == "recruiter"`. |
| `TR-11` | `interview` (`open`) | `withdrawn` (`closed`) | `withdraw_application` | `requester`, `agent`, `owner` | `viewer`, `recruiter` | Candidate/representative withdrawal. |
| `TR-12` | `offer` (`open`) | `hired` (`closed`) | `confirm_hire` | `requester`, `recruiter` | `viewer`, `agent`, `owner` | Offer acceptance recorded. |
| `TR-13` | `offer` (`open`) | `rejected` (`closed`) | `close_offer_declined` | `recruiter` | `viewer`, `requester`, `agent`, `owner` | `reviewer_role == "recruiter"`. |
| `TR-14` | `offer` (`open`) | `withdrawn` (`closed`) | `withdraw_application` | `requester`, `agent`, `owner` | `viewer`, `recruiter` | Candidate declines & withdraws. |
| `TR-TERM` | `closed` / `withdrawn` / `rejected` / `hired` (`closed`) | *Any* | *None permitted* | *None* | **All roles (`requester`, `agent`, `owner`, `recruiter`, `viewer`)** | Terminal states are immutable; re-application requires a new `application_id`. |

---

## 5. Practice Data Routing Summary (`practice-data.csv`)

When the 24 records in `input/practice-data.csv` are evaluated against this transition matrix:
- **9 `open` records** (`in_review_active` / `active_screening`):
  - **6 assigned to `recruiter`** (`APPLICATION-0011`, `0016`, `0017`, `0018`, `0020`, `0022`): Recruiter can advance to `interview`, `rejected`, or `closed`; submitter can `withdraw`.
  - **3 assigned to `viewer`** (`APPLICATION-0015`, `0023`, `0024`): Reviewer actions are **blocked** (`viewer` has read-only access); only submitter-side withdrawal is permitted until reassigned to a `recruiter`.
- **10 `pending` records** (`submitted_awaiting_review` / `intake_queue`):
  - **6 assigned to `recruiter`** (`APPLICATION-0001`, `0006`, `0008`, `0009`, `0013`, `0014`): Recruiter can begin screening (`pending -> open`) or close (`pending -> closed`); submitter can withdraw.
  - **4 assigned to `viewer`** (`APPLICATION-0002`, `0003`, `0019`, `0021`): Reviewer actions are **blocked** (`viewer` cannot move `pending -> open`); requires a `recruiter` reviewer assignment to enter active screening.
- **5 `closed` records** (`application_closed` / `archived_closed`):
  - `APPLICATION-0004`, `0005`, `0007`, `0010`, `0012`: **Terminal**; no outgoing transitions permitted for any actor.
