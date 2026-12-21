"""Task 01 Candidate Workflow Engine (Pending -> Open -> Closed).

Implements strictly the Task 01 workflow states (pending, open, closed),
proposed transition rules (Pending -> Open, Pending -> Closed, Open -> Closed,
Closed -> Any state not permitted), and reviewer role permissions (recruiter vs viewer),
while preserving all original practice-data.csv fields verbatim.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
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

# Maps each supplied status -> (candidate_visibility_label, recruiter_state_label, is_terminal)
STATE_DEFINITIONS: dict[str, tuple[str, str, bool]] = {
    "pending": ("Awaiting Review (Initial State)", "Intake Queue", False),
    "open": ("Active / Under Review", "Active Processing", False),
    "closed": ("Processing Complete (Final)", "Archived / Closed", True),
}

# Exact proposed Task 01 transition rules: (from_status, to_status) -> allowed reviewer_roles
TRANSITION_RULES: dict[tuple[str, str], frozenset[str]] = {
    ("pending", "open"): frozenset({"recruiter"}),
    ("pending", "closed"): frozenset({"recruiter"}),
    ("open", "closed"): frozenset({"recruiter"}),
}


@dataclass(frozen=True)
class ValidationResult:
    """Validation outcome for a single application record."""

    validation_status: str
    date_format_status: str
    errors: tuple[str, ...]
    warnings: tuple[str, ...]


def classify_submitted_date(raw_value: str | None) -> str:
    """Classify submitted_date without silently modifying or replacing missing values."""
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


def validate_record(
    record: dict[str, Any],
    *,
    strict_iso: bool = False,
    seen_ids: set[str] | None = None,
) -> ValidationResult:
    """Validate an application record against documented schema and unit rules."""
    errors: list[str] = []
    warnings: list[str] = []

    missing_fields = [
        f for f in REQUIRED_FIELDS if record.get(f) is None or str(record.get(f)).strip() == ""
    ]
    if missing_fields:
        errors.append(f"MISSING_REQUIRED_FIELDS: {', '.join(missing_fields)}")

    app_id = str(record.get("application_id") or "").strip()
    if app_id:
        if not APP_ID_RE.match(app_id):
            errors.append(f"INVALID_APPLICATION_ID: {app_id!r}")
        if seen_ids is not None:
            if app_id in seen_ids:
                errors.append(f"DUPLICATE_APPLICATION_ID: {app_id!r}")
            else:
                seen_ids.add(app_id)

    role = str(record.get("role") or "").strip()
    if role and role not in VALID_APPLICATION_ROLES:
        errors.append(f"INVALID_ROLE: {role!r} not in {sorted(VALID_APPLICATION_ROLES)}")

    status = str(record.get("status") or "").strip()
    if status and status not in VALID_STATUSES:
        errors.append(f"INVALID_STATUS: {status!r} not in {sorted(VALID_STATUSES)}")

    reviewer_role = str(record.get("reviewer_role") or "").strip()
    if reviewer_role and reviewer_role not in VALID_REVIEWER_ROLES:
        errors.append(
            f"INVALID_REVIEWER_ROLE: {reviewer_role!r} not in {sorted(VALID_REVIEWER_ROLES)}"
        )

    raw_date = record.get("submitted_date")
    date_status = classify_submitted_date(None if raw_date is None else str(raw_date))
    if date_status == "INVALID_FORMAT":
        errors.append(
            f"INVALID_SUBMITTED_DATE_UNIT: {raw_date!r} does not conform to ISO date/time"
        )
    elif date_status == "PLACEHOLDER_SYNTHETIC":
        msg = (
            f"NON_ISO_PLACEHOLDER_DATE: {raw_date!r} preserved verbatim "
            "(documented unit is ISO date/time)"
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

    return ValidationResult(
        validation_status=val_status,
        date_format_status=date_status,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def get_allowed_next_statuses(current_status: str, reviewer_role: str) -> list[str]:
    """Return allowed target statuses for reviewer_role from current_status."""
    if current_status not in STATE_DEFINITIONS or STATE_DEFINITIONS[current_status][2]:
        return []
    return sorted(
        to_status
        for (from_status, to_status), allowed_reviewers in TRANSITION_RULES.items()
        if from_status == current_status and reviewer_role in allowed_reviewers
    )


def attempt_transition(
    record: dict[str, Any],
    *,
    acting_reviewer_role: str,
    target_status: str,
    strict_iso: bool = False,
) -> dict[str, Any]:
    """Evaluate and optionally apply a Task 01 workflow transition."""
    current_status = str(record.get("status") or "").strip()
    app_id = str(record.get("application_id") or "").strip()

    validation = validate_record(record, strict_iso=strict_iso)
    if validation.validation_status == "FAIL":
        return {
            "application_id": app_id,
            "acting_reviewer_role": acting_reviewer_role,
            "from_status": current_status,
            "to_status": target_status,
            "decision": "DENIED",
            "code": "INVALID_RECORD",
            "reason": "; ".join(validation.errors),
            "record": record,
        }

    if acting_reviewer_role not in VALID_REVIEWER_ROLES:
        return {
            "application_id": app_id,
            "acting_reviewer_role": acting_reviewer_role,
            "from_status": current_status,
            "to_status": target_status,
            "decision": "DENIED",
            "code": "UNAUTHORIZED_ROLE",
            "reason": f"Only 'recruiter' can change status; {acting_reviewer_role!r} is not permitted",
            "record": record,
        }

    if acting_reviewer_role == "viewer":
        return {
            "application_id": app_id,
            "acting_reviewer_role": acting_reviewer_role,
            "from_status": current_status,
            "to_status": target_status,
            "decision": "DENIED",
            "code": "UNAUTHORIZED_VIEWER_READ_ONLY",
            "reason": "Reviewer role 'viewer' has read-only permission and cannot change status",
            "record": record,
        }

    if STATE_DEFINITIONS[current_status][2]:
        return {
            "application_id": app_id,
            "acting_reviewer_role": acting_reviewer_role,
            "from_status": current_status,
            "to_status": target_status,
            "decision": "DENIED",
            "code": "TERMINAL_STATE_CLOSED",
            "reason": "Status 'closed' is terminal; no further status changes are permitted",
            "record": record,
        }

    allowed_reviewers = TRANSITION_RULES.get((current_status, target_status))
    if allowed_reviewers is None or acting_reviewer_role not in allowed_reviewers:
        return {
            "application_id": app_id,
            "acting_reviewer_role": acting_reviewer_role,
            "from_status": current_status,
            "to_status": target_status,
            "decision": "DENIED",
            "code": "PROHIBITED_TRANSITION",
            "reason": f"Transition {current_status!r} -> {target_status!r} is not permitted",
            "record": record,
        }

    updated = dict(record)
    updated["status"] = target_status
    cand_label, rec_label, is_term = STATE_DEFINITIONS[target_status]
    updated["candidate_visibility_label"] = cand_label
    updated["recruiter_state_label"] = rec_label
    updated["is_terminal"] = is_term
    updated["allowed_next_statuses"] = get_allowed_next_statuses(
        target_status, str(updated.get("reviewer_role", ""))
    )

    return {
        "application_id": app_id,
        "acting_reviewer_role": acting_reviewer_role,
        "from_status": current_status,
        "to_status": target_status,
        "decision": "ALLOWED",
        "code": "TRANSITION_APPLIED",
        "reason": f"Applied {current_status} -> {target_status} by {acting_reviewer_role}",
        "record": updated,
    }


def enrich_record(
    raw: dict[str, Any],
    *,
    strict_iso: bool = False,
    seen_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Attach derived Task 01 workflow metadata while preserving original fields verbatim."""
    validation = validate_record(raw, strict_iso=strict_iso, seen_ids=seen_ids)
    status = str(raw.get("status") or "").strip()
    reviewer_role = str(raw.get("reviewer_role") or "").strip()

    if status in STATE_DEFINITIONS:
        cand_label, rec_label, is_terminal = STATE_DEFINITIONS[status]
    else:
        cand_label = "Unmapped Status"
        rec_label = "Unmapped Status"
        is_terminal = False

    allowed_next = (
        get_allowed_next_statuses(status, reviewer_role)
        if status in STATE_DEFINITIONS and reviewer_role in VALID_REVIEWER_ROLES
        else []
    )
    notes = list(validation.errors) + list(validation.warnings)

    return {
        "application_id": raw.get("application_id", ""),
        "role": raw.get("role", ""),
        "status": raw.get("status", ""),
        "submitted_date": raw.get("submitted_date", ""),
        "reviewer_role": raw.get("reviewer_role", ""),
        "candidate_visibility_label": cand_label,
        "recruiter_state_label": rec_label,
        "reviewer_can_transition": bool(allowed_next),
        "is_terminal": is_terminal,
        "allowed_next_statuses": allowed_next,
        "date_format_status": validation.date_format_status,
        "validation_status": validation.validation_status,
        "validation_notes": "; ".join(notes) if notes else "OK",
    }


def process_csv(
    input_csv: Path,
    output_dir: Path,
    *,
    strict_iso: bool = False,
) -> dict[str, Any]:
    """Read input CSV without modifying it and emit Task 01 workflow outputs."""
    if not input_csv.exists():
        raise FileNotFoundError(f"Input file not found: {input_csv}")

    raw_text = input_csv.read_text(encoding="utf-8").strip()
    if not raw_text:
        raise ValueError(f"Empty input file: {input_csv}")

    with input_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError(f"Missing CSV header in: {input_csv}")
        missing_headers = [h for h in REQUIRED_FIELDS if h not in reader.fieldnames]
        if missing_headers:
            raise ValueError(f"Missing required CSV headers: {missing_headers}")
        rows = list(reader)

    if not rows:
        raise ValueError(f"Input CSV contains header only and zero data rows: {input_csv}")

    seen_ids: set[str] = set()
    enriched = [enrich_record(row, strict_iso=strict_iso, seen_ids=seen_ids) for row in rows]

    output_dir.mkdir(parents=True, exist_ok=True)
    out_csv = output_dir / "workflow-output.csv"
    out_json = output_dir / "workflow-output.json"
    out_summary = output_dir / "audit-summary.json"

    csv_fields = [
        "application_id",
        "role",
        "status",
        "submitted_date",
        "reviewer_role",
        "candidate_visibility_label",
        "recruiter_state_label",
        "reviewer_can_transition",
        "is_terminal",
        "allowed_next_statuses",
        "date_format_status",
        "validation_status",
        "validation_notes",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()
        for rec in enriched:
            row_out = dict(rec)
            row_out["allowed_next_statuses"] = "|".join(rec["allowed_next_statuses"])
            writer.writerow(row_out)

    out_json.write_text(
        json.dumps({"dataset_label": "synthetic-practice-dataset", "records": enriched}, indent=2) + "\n",
        encoding="utf-8",
    )

    summary = {
        "dataset_label": "synthetic-practice-dataset",
        "source_file": str(input_csv.as_posix()),
        "total_records": len(enriched),
        "status_counts": dict(Counter(r["status"] for r in enriched)),
        "role_counts": dict(Counter(r["role"] for r in enriched)),
        "reviewer_role_counts": dict(Counter(r["reviewer_role"] for r in enriched)),
        "reviewer_can_transition_counts": dict(
            Counter(str(r["reviewer_can_transition"]) for r in enriched)
        ),
        "date_format_status_counts": dict(Counter(r["date_format_status"] for r in enriched)),
        "validation_status_counts": dict(Counter(r["validation_status"] for r in enriched)),
    }
    out_summary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Task 01 Candidate Workflow Engine.")
    parser.add_argument("--input", type=Path, default=Path("input/practice-data.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--strict-iso", action="store_true")
    args = parser.parse_args()
    summary = process_csv(args.input, args.output_dir, strict_iso=args.strict_iso)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
