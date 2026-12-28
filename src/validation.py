"""Validation and workflow rules for SWYNEX Application API (Task 02).

Strictly uses supplied status values (pending, open, closed), keeps application
`role` (owner, agent, requester) separate from `reviewer_role` (recruiter, viewer),
and never silently modifies or fills missing or placeholder `submitted_date` values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

REQUIRED_FIELDS = (
    "application_id",
    "role",
    "status",
    "submitted_date",
    "reviewer_role",
)

VALID_APPLICATION_ROLES = frozenset({"owner", "agent", "requester"})
VALID_STATUSES = frozenset({"pending", "open", "closed"})
VALID_REVIEWER_ROLES = frozenset({"recruiter", "viewer"})

APP_ID_RE = re.compile(r"^APPLICATION-[0-9]{4,}$")
ISO_DATE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?)?$"
)
PLACEHOLDER_DATE_RE = re.compile(r"^Submitted Date [1-9][0-9]*$")

# status -> (candidate_visibility_label, recruiter_state_label, is_terminal)
STATE_DEFINITIONS: dict[str, tuple[str, str, bool]] = {
    "pending": ("Awaiting Review (Initial State)", "Intake Queue", False),
    "open": ("Active / Under Review", "Active Processing", False),
    "closed": ("Processing Complete (Final)", "Archived / Closed", True),
}

# Proposed transition rules: (from_status, to_status) -> allowed acting reviewer_roles
TRANSITION_RULES: dict[tuple[str, str], frozenset[str]] = {
    ("pending", "open"): frozenset({"recruiter"}),
    ("pending", "closed"): frozenset({"recruiter"}),
    ("open", "closed"): frozenset({"recruiter"}),
}


@dataclass(frozen=True)
class FieldValidation:
    validation_status: str
    date_format_status: str
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return self.validation_status != "FAIL"


def classify_submitted_date(raw_value: Any) -> str:
    """Classify submitted_date verbatim without replacing missing/placeholder values."""
    if raw_value is None or str(raw_value).strip() == "":
        return "MISSING"
    value = str(raw_value).strip()
    if ISO_DATE_RE.match(value):
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return "VALID_ISO_8601"
        except ValueError:
            return "INVALID_FORMAT"
    if PLACEHOLDER_DATE_RE.match(value):
        return "PLACEHOLDER_SYNTHETIC"
    return "INVALID_FORMAT"


def validate_application_payload(
    payload: dict[str, Any],
    *,
    strict_iso: bool = False,
) -> FieldValidation:
    """Validate incoming create payload against schema, enum, and date rules."""
    if not isinstance(payload, dict):
        return FieldValidation(
            validation_status="FAIL",
            date_format_status="MISSING",
            errors=("INVALID_BODY: JSON object expected",),
            warnings=(),
        )

    errors: list[str] = []
    warnings: list[str] = []

    missing = [
        field
        for field in REQUIRED_FIELDS
        if payload.get(field) is None or str(payload.get(field)).strip() == ""
    ]
    if missing:
        errors.append(f"MISSING_REQUIRED_FIELDS: {', '.join(missing)}")

    app_id = str(payload.get("application_id") or "").strip()
    if app_id and not APP_ID_RE.match(app_id):
        errors.append(
            f"INVALID_APPLICATION_ID: {app_id!r} must match ^APPLICATION-[0-9]{{4,}}$"
        )

    role = str(payload.get("role") or "").strip()
    if role and role not in VALID_APPLICATION_ROLES:
        errors.append(
            f"INVALID_ROLE: {role!r} not in {sorted(VALID_APPLICATION_ROLES)}"
        )

    status = str(payload.get("status") or "").strip()
    if status and status not in VALID_STATUSES:
        errors.append(
            f"INVALID_STATUS: {status!r} not in {sorted(VALID_STATUSES)}"
        )

    reviewer_role = str(payload.get("reviewer_role") or "").strip()
    if reviewer_role and reviewer_role not in VALID_REVIEWER_ROLES:
        errors.append(
            f"INVALID_REVIEWER_ROLE: {reviewer_role!r} not in {sorted(VALID_REVIEWER_ROLES)}"
        )

    date_status = classify_submitted_date(payload.get("submitted_date"))
    if date_status == "INVALID_FORMAT":
        errors.append(
            f"INVALID_SUBMITTED_DATE_UNIT: {payload.get('submitted_date')!r} is not ISO date/time"
        )
    elif date_status == "PLACEHOLDER_SYNTHETIC":
        msg = (
            f"NON_ISO_PLACEHOLDER_DATE: {payload.get('submitted_date')!r} "
            "preserved verbatim (documented unit is ISO date/time)"
        )
        if strict_iso:
            errors.append(msg)
        else:
            warnings.append(msg)

    if errors:
        val_status = "FAIL"
    elif warnings:
        val_status = "WARN_NON_ISO_PLACEHOLDER"
    else:
        val_status = "PASS"

    return FieldValidation(
        validation_status=val_status,
        date_format_status=date_status,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def get_allowed_next_statuses(current_status: str, reviewer_role: str) -> list[str]:
    """Return allowed outgoing states for the given reviewer_role."""
    if current_status not in STATE_DEFINITIONS or STATE_DEFINITIONS[current_status][2]:
        return []
    return sorted(
        to_status
        for (from_status, to_status), allowed in TRANSITION_RULES.items()
        if from_status == current_status and reviewer_role in allowed
    )


def evaluate_status_change(
    *,
    application_id: str,
    current_status: str,
    target_status: str,
    acting_reviewer_role: str,
) -> tuple[bool, int, str, str]:
    """Evaluate a status transition.

    Returns (allowed, http_status, code, reason).
    """
    actor = str(acting_reviewer_role or "").strip().lower()
    target = str(target_status or "").strip().lower()
    current = str(current_status or "").strip().lower()

    if not actor:
        return (
            False,
            400,
            "MISSING_ACTING_REVIEWER_ROLE",
            "Field 'acting_reviewer_role' is required ('recruiter' or 'viewer').",
        )
    if actor not in VALID_REVIEWER_ROLES:
        return (
            False,
            403,
            "UNAUTHORIZED_ROLE",
            f"Role {actor!r} is not recognized as a valid reviewer_role ('recruiter' or 'viewer').",
        )
    if actor == "viewer":
        return (
            False,
            403,
            "UNAUTHORIZED_VIEWER_READ_ONLY",
            "Reviewer role 'viewer' is read-only and cannot change application statuses.",
        )
    if not target:
        return (
            False,
            400,
            "MISSING_TARGET_STATUS",
            "Field 'status' is required ('pending', 'open', or 'closed').",
        )
    if target not in VALID_STATUSES:
        return (
            False,
            400,
            "INVALID_STATUS",
            f"Status {target!r} is invalid; expected one of {sorted(VALID_STATUSES)}.",
        )
    if current in STATE_DEFINITIONS and STATE_DEFINITIONS[current][2]:
        return (
            False,
            409,
            "TERMINAL_STATE_CLOSED",
            f"Application {application_id} is 'closed' (terminal); no further status changes are permitted.",
        )
    allowed_reviewers = TRANSITION_RULES.get((current, target))
    if allowed_reviewers is None or actor not in allowed_reviewers:
        return (
            False,
            409,
            "PROHIBITED_TRANSITION",
            f"Transition {current!r} -> {target!r} is not permitted.",
        )
    return (
        True,
        200,
        "TRANSITION_APPLIED",
        f"Updated {application_id}: {current} -> {target} by {actor}.",
    )


def enrich_row(row: dict[str, Any]) -> dict[str, Any]:
    """Attach derived workflow metadata while preserving original 5 fields verbatim."""
    status = str(row["status"])
    reviewer_role = str(row["reviewer_role"])
    cand_label, rec_label, is_terminal = STATE_DEFINITIONS.get(
        status, ("Unmapped Status", "Unmapped Status", False)
    )
    allowed_next = get_allowed_next_statuses(status, reviewer_role)
    return {
        "application_id": row["application_id"],
        "role": row["role"],
        "status": status,
        "submitted_date": row["submitted_date"],
        "reviewer_role": reviewer_role,
        "source": row.get("source", "supplied_csv"),
        "candidate_visibility_label": cand_label,
        "recruiter_state_label": rec_label,
        "reviewer_can_transition": bool(allowed_next),
        "is_terminal": is_terminal,
        "allowed_next_statuses": allowed_next,
        "date_format_status": row["date_format_status"],
        "validation_status": row["validation_status"],
        "validation_notes": row["validation_notes"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
