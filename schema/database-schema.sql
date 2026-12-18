-- SWYNEX HR & Recruitment Management Portal
-- Relational Database Schema (SQLite / ANSI-compatible DDL)
-- Preserves all supplied CSV fields verbatim and documents portal metadata tables.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (account_type IN ('recruiter', 'viewer', 'candidate')),
    mapped_application_role TEXT CHECK (mapped_application_role IN ('owner', 'agent', 'requester') OR mapped_application_role IS NULL),
    is_synthetic INTEGER NOT NULL DEFAULT 1 CHECK (is_synthetic IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS workflow_states (
    state_key TEXT PRIMARY KEY CHECK (state_key IN ('pending', 'open', 'closed')),
    display_name TEXT NOT NULL,
    description TEXT NOT NULL,
    candidate_state_label TEXT NOT NULL,
    recruiter_state_label TEXT NOT NULL,
    allowed_actions TEXT NOT NULL,
    responsible_role TEXT NOT NULL,
    transition_conditions TEXT NOT NULL,
    is_terminal INTEGER NOT NULL DEFAULT 0 CHECK (is_terminal IN (0, 1)),
    sort_order INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_transitions (
    id TEXT PRIMARY KEY,
    from_state TEXT NOT NULL REFERENCES workflow_states(state_key) ON DELETE RESTRICT,
    to_state TEXT NOT NULL REFERENCES workflow_states(state_key) ON DELETE RESTRICT,
    action_name TEXT NOT NULL,
    allowed_account_types TEXT NOT NULL,
    transition_condition TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (from_state, to_state)
);

CREATE TABLE IF NOT EXISTS applications (
    application_id TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('owner', 'agent', 'requester')),
    status TEXT NOT NULL REFERENCES workflow_states(state_key) ON DELETE RESTRICT,
    submitted_date TEXT NOT NULL,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('recruiter', 'viewer')),
    date_format_status TEXT NOT NULL CHECK (date_format_status IN ('VALID_ISO_8601', 'PLACEHOLDER_SYNTHETIC', 'MISSING', 'INVALID_FORMAT')),
    source_origin TEXT NOT NULL DEFAULT 'supplied_practice_csv' CHECK (source_origin IN ('supplied_practice_csv', 'csv_import', 'synthetic_test')),
    synthetic_owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS application_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(application_id) ON DELETE CASCADE,
    from_status TEXT NOT NULL,
    to_status TEXT NOT NULL,
    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_username TEXT NOT NULL,
    actor_account_type TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('ALLOWED', 'DENIED')),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS validation_results (
    test_id TEXT PRIMARY KEY,
    test_case TEXT NOT NULL,
    expected TEXT NOT NULL DEFAULT '',
    observed TEXT NOT NULL DEFAULT '',
    pass_fail TEXT NOT NULL DEFAULT 'PENDING' CHECK (pass_fail IN ('PENDING', 'PASS', 'FAIL')),
    evidence TEXT NOT NULL DEFAULT '',
    executed_by TEXT,
    executed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);
CREATE INDEX IF NOT EXISTS idx_applications_role ON applications(role);
CREATE INDEX IF NOT EXISTS idx_applications_reviewer_role ON applications(reviewer_role);
CREATE INDEX IF NOT EXISTS idx_history_app_id ON application_status_history(application_id);
