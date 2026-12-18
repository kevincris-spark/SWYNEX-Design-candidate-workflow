# Relational Database Design (`swynex_portal.db`)

**DDL Source:** [`schema/database-schema.sql`](./database-schema.sql)

## Tables & Constraints

1. **`users`**
   - **PK:** `id`
   - **Columns:** `username` (UNIQUE), `display_name`, `account_type` (`CHECK IN ('recruiter', 'viewer', 'candidate')`), `mapped_application_role` (`owner` | `agent` | `requester` | `NULL`), `is_synthetic`, `created_at`
   - **Purpose:** Stores synthetic portal accounts for RBAC demonstration and candidate ownership mapping (since `practice-data.csv` contains no candidate account IDs).

2. **`workflow_states`**
   - **PK:** `state_key` (`pending`, `open`, `closed`)
   - **Columns:** `display_name`, `description`, `candidate_state_label`, `recruiter_state_label`, `allowed_actions`, `responsible_role`, `transition_conditions`, `is_terminal`, `sort_order`
   - **Purpose:** Defines the application lifecycle (`Pending -> Open -> Closed`) and synchronized candidate/recruiter views.

3. **`workflow_transitions`**
   - **PK:** `id` (`WT-01`, `WT-02`, `WT-03`)
   - **FKs:** `from_state -> workflow_states(state_key)`, `to_state -> workflow_states(state_key)`
   - **Unique Constraint:** `(from_state, to_state)`
   - **Purpose:** Enforces permitted transitions (`Pending -> Open`, `Pending -> Closed`, `Open -> Closed`) while locking `Closed` as terminal.

4. **`applications`**
   - **PK:** `application_id` (`TEXT`, preserved verbatim)
   - **Supplied CSV Fields (Preserved Verbatim):** `application_id`, `role` (`CHECK IN ('owner','agent','requester')`), `status` (`FK -> workflow_states(state_key)`), `submitted_date` (`TEXT` preserved verbatim), `reviewer_role` (`CHECK IN ('recruiter','viewer')`)
   - **Portal Metadata Fields:** `date_format_status`, `source_origin` (`supplied_practice_csv` | `csv_import` | `synthetic_test`), `synthetic_owner_user_id` (`FK -> users(id)`), `created_at`, `updated_at`

5. **`application_status_history`**
   - **PK:** `id`
   - **FKs:** `application_id -> applications(application_id)`, `actor_user_id -> users(id)`
   - **Purpose:** Immutable audit log recording both `ALLOWED` and backend-blocked `DENIED` transition attempts with timestamps and reasons.

6. **`validation_results`**
   - **PK:** `test_id` (`T01`, `T02`, `T03`, ...)
   - **Columns:** `test_case`, `expected`, `observed`, `pass_fail` (`PENDING` | `PASS` | `FAIL`), `evidence`, `executed_by`, `executed_at`
   - **Purpose:** Seeded from `input/validation-template.csv` in `PENDING` state until executed or recorded with observed evidence.
