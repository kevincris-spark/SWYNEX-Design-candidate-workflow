"""Candidate and Recruiter Workflow Engine for Simulated Recruitment Portal.

Implements state mapping, RBAC transition permissions, input validation without
silent replacement of missing/non-conforming values, and reproducible output
generation for CURRICULUM V2 / TASK 01.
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

VALID_ROLES = frozenset({"owner", "agent", "requester"})
VALID_PORTAL_STATUSES = frozenset({"pending", "open", "closed"})
VALID_REVIEWER_ROLES = frozenset({"recruiter", "viewer"})
VALID_ACTORS = VALID_ROLES | VALID_REVIEWER_ROLES

APP_ID_RE = re.compile(r"^APPLICATION-[0-9]{4,}$")
ISO_DATE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?)?$"
)
PLACEHOLDER_DATE_RE = re.compile(r"^Submitted Date [1-9][0-9]*$")

# Maps each workflow_stage -> (portal_status, candidate_state, recruiter_state, is_terminal)
STAGE_STATE_MAP: dict[str, tuple[str, str, str, bool]] = {
    "draft": ("pending", "drafting", "not_visible", False),
    "pending": ("pending", "submitted_awaiting_review", "intake_queue", False),
    "open": ("open", "in_review_active", "active_screening", False),
    "interview": ("open", "interview_scheduled", "interview_stage", False),
    "offer": ("open", "offer_extended", "offer_pending_decision", False),
    "withdrawn": ("closed", "withdrawn_by_candidate", "closed_candidate_withdrew", True),
    "rejected": ("closed", "not_selected", "closed_rejected", True),
    "hired": ("closed", "offer_accepted_hired", "closed_hired", True),
    "closed": ("closed", "application_closed", "archived_closed", True),
}

# Transition permissions: (from_stage, to_stage) -> (transition_id, allowed_actors)
TRANSITION_RULES: dict[tuple[str, str], tuple[str, frozenset[str]]] = {
    ("draft", "pending"): ("TR-01", frozenset({"requester", "agent", "owner"})),
    ("pending", "open"): ("TR-02", frozenset({"recruiter"})),
    ("pending", "closed"): ("TR-03", frozenset({"recruiter", "owner"})),
    ("pending", "withdrawn"): ("TR-04", frozenset({"requester", "agent", "owner"})),
    ("open", "interview"): ("TR-05", frozenset({"recruiter"})),
    ("open", "rejected"): ("TR-06", frozenset({"recruiter"})),
    ("open", "closed"): ("TR-07", frozenset({"recruiter"})),
    ("open", "withdrawn"): ("TR-08", frozenset({"requester", "agent", "owner"})),
    ("interview", "offer"): ("TR-09", frozenset({"recruiter"})),
    ("interview", "rejected"): ("TR-10", frozenset({"recruiter"})),
    ("interview", "withdrawn"): ("TR-11", frozenset({"requester", "agent", "owner"})),
    ("offer", "hired"): ("TR-12", frozenset({"requester", "recruiter"})),
    ("offer", "rejected"): ("TR-13", frozenset({"recruiter"})),
    ("offer", "withdrawn"): ("TR-14", frozenset({"requester", "agent", "owner"})),
}


@dataclass(frozen=True)
class ValidationResult:
    """Result of validating a single application record."""

    validation_status: str
    date_format_status: str
    errors: tuple[str, ...]
    warnings: tuple[str, ...]


def classify_submitted_date(raw_value: str | None) -> str:
    """Classify submitted_date without altering or guessing missing values."""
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
    if role and role not in VALID_ROLES:
        errors.append(f"INVALID_ROLE: {role!r} not in {sorted(VALID_ROLES)}")

    status = str(record.get("status") or "").strip()
    if status and status not in VALID_PORTAL_STATUSES:
        errors.append(f"INVALID_STATUS: {status!r} not in {sorted(VALID_PORTAL_STATUSES)}")

    reviewer_role = str(record.get("reviewer_role") or "").strip()
    if reviewer_role and reviewer_role not in VALID_REVIEWER_ROLES:
        errors.append(
            f"INVALID_REVIEWER_ROLE: {reviewer_role!r} not in {sorted(VALID_REVIEWER_ROLES)}"
        )

    raw_date = record.get("submitted_date")
    date_status = classify_submitted_date(None if raw_date is None else str(raw_date))
    if date_status == "MISSING":
        # Already captured in missing_fields if blank, ensure explicit unit note.
        if "submitted_date" not in missing_fields:
            errors.append("MISSING_SUBMITTED_DATE")
    elif date_status == "INVALID_FORMAT":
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


def get_allowed_transitions(stage: str, actor_role: str) -> list[str]:
    """Return sorted target stages permitted for actor_role from stage."""
    if stage not in STAGE_STATE_MAP or STAGE_STATE_MAP[stage][3]:
        return []
    return sorted(
        to_stage
        for (from_stage, to_stage), (_, allowed_actors) in TRANSITION_RULES.items()
        if from_stage == stage and actor_role in allowed_actors
    )


def attempt_transition(
    record: dict[str, Any],
    *,
    actor_role: str,
    target_stage: str,
    strict_iso: bool = False,
) -> dict[str, Any]:
    """Evaluate and optionally execute a workflow transition with RBAC checks."""
    current_stage = str(record.get("workflow_stage") or record.get("status") or "").strip()
    app_id = str(record.get("application_id") or "").strip()

    validation = validate_record(record, strict_iso=strict_iso)
    if validation.validation_status == "FAIL":
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "INVALID_RECORD",
            "reason": "; ".join(validation.errors),
            "record": record,
        }

    if actor_role not in VALID_ACTORS:
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "UNKNOWN_ACTOR_ROLE",
            "reason": f"Actor role {actor_role!r} is not recognized",
            "record": record,
        }

    if actor_role == "viewer":
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "UNAUTHORIZED_VIEWER_READ_ONLY",
            "reason": "Role 'viewer' is read-only and has zero state-transition permissions",
            "record": record,
        }

    # Submitter actors can only act if their role matches the record's submitter role
    if actor_role in VALID_ROLES and actor_role != record.get("role"):
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "ACTOR_ROLE_MISMATCH",
            "reason": (
                f"Submitter actor {actor_role!r} does not match record submitter role "
                f"{record.get('role')!r}"
            ),
            "record": record,
        }

    if actor_role in VALID_REVIEWER_ROLES and actor_role != record.get("reviewer_role"):
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "REVIEWER_ROLE_MISMATCH",
            "reason": (
                f"Assigned reviewer_role is {record.get('reviewer_role')!r}; "
                f"actor {actor_role!r} cannot execute reviewer transition"
            ),
            "record": record,
        }

    if current_stage not in STAGE_STATE_MAP:
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "UNKNOWN_CURRENT_STAGE",
            "reason": f"Current stage {current_stage!r} is undefined",
            "record": record,
        }

    if STAGE_STATE_MAP[current_stage][3]:
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "TERMINAL_STATE_IMMUTABLE",
            "reason": f"Terminal stage {current_stage!r} cannot transition to {target_stage!r}",
            "record": record,
        }

    rule = TRANSITION_RULES.get((current_stage, target_stage))
    if rule is None:
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "INVALID_TRANSITION_PATH",
            "reason": f"No transition rule from {current_stage!r} to {target_stage!r}",
            "record": record,
        }

    transition_id, allowed_actors = rule
    if actor_role not in allowed_actors:
        return {
            "application_id": app_id,
            "actor_role": actor_role,
            "from_stage": current_stage,
            "to_stage": target_stage,
            "decision": "DENIED",
            "code": "UNAUTHORIZED_ROLE_FOR_TRANSITION",
            "reason": (
                f"{transition_id} ({current_stage} -> {target_stage}) permits "
                f"{sorted(allowed_actors)}, not {actor_role!r}"
            ),
            "record": record,
        }

    new_status, candidate_state, recruiter_state, is_terminal = STAGE_STATE_MAP[target_stage]
    updated_record = dict(record)
    updated_record["status"] = new_status
    updated_record["workflow_stage"] = target_stage
    updated_record["candidate_state"] = candidate_state
    updated_record["recruiter_state"] = recruiter_state
    updated_record["is_terminal"] = is_terminal

    return {
        "application_id": app_id,
        "actor_role": actor_role,
        "from_stage": current_stage,
        "to_stage": target_stage,
        "transition_id": transition_id,
        "decision": "ALLOWED",
        "code": "TRANSITION_APPLIED",
        "reason": f"Applied {transition_id}: {current_stage} -> {target_stage} by {actor_role}",
        "record": updated_record,
    }


def enrich_record(
    raw: dict[str, Any],
    *,
    strict_iso: bool = False,
    seen_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Map an input record to synchronized candidate/recruiter workflow states."""
    validation = validate_record(raw, strict_iso=strict_iso, seen_ids=seen_ids)
    status = str(raw.get("status") or "").strip()
    role = str(raw.get("role") or "").strip()
    reviewer_role = str(raw.get("reviewer_role") or "").strip()

    if status in STAGE_STATE_MAP:
        _, candidate_state, recruiter_state, is_terminal = STAGE_STATE_MAP[status]
        workflow_stage = status
    else:
        candidate_state = "unmapped_invalid_status"
        recruiter_state = "unmapped_invalid_status"
        is_terminal = False
        workflow_stage = "invalid"

    allowed_submitter = (
        get_allowed_transitions(workflow_stage, role)
        if workflow_stage in STAGE_STATE_MAP and role in VALID_ROLES
        else []
    )
    allowed_reviewer = (
        get_allowed_transitions(workflow_stage, reviewer_role)
        if workflow_stage in STAGE_STATE_MAP and reviewer_role in VALID_REVIEWER_ROLES
        else []
    )

    notes = list(validation.errors) + list(validation.warnings)
    return {
        "application_id": raw.get("application_id", ""),
        "role": raw.get("role", ""),
        "status": raw.get("status", ""),
        "submitted_date": raw.get("submitted_date", ""),
        "reviewer_role": raw.get("reviewer_role", ""),
        "workflow_stage": workflow_stage,
        "candidate_state": candidate_state,
        "recruiter_state": recruiter_state,
        "reviewer_can_transition": bool(allowed_reviewer),
        "is_terminal": is_terminal,
        "allowed_submitter_transitions": allowed_submitter,
        "allowed_reviewer_transitions": allowed_reviewer,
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
    """Read input CSV (never mutating it) and write enriched workflow outputs."""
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
        "workflow_stage",
        "candidate_state",
        "recruiter_state",
        "reviewer_can_transition",
        "is_terminal",
        "allowed_submitter_transitions",
        "allowed_reviewer_transitions",
        "date_format_status",
        "validation_status",
        "validation_notes",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()
        for rec in enriched:
            row_out = dict(rec)
            row_out["allowed_submitter_transitions"] = "|".join(
                rec["allowed_submitter_transitions"]
            )
            row_out["allowed_reviewer_transitions"] = "|".join(
                rec["allowed_reviewer_transitions"]
            )
            writer.writerow(row_out)

    json_payload = {
        "dataset_label": "synthetic-practice-dataset",
        "records": enriched,
    }
    out_json.write_text(json.dumps(json_payload, indent=2) + "\n", encoding="utf-8")

    summary = {
        "dataset_label": "synthetic-practice-dataset",
        "source_file": str(input_csv.as_posix()),
        "total_records": len(enriched),
        "status_counts": dict(Counter(r["status"] for r in enriched)),
        "candidate_state_counts": dict(Counter(r["candidate_state"] for r in enriched)),
        "recruiter_state_counts": dict(Counter(r["recruiter_state"] for r in enriched)),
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
    parser = argparse.ArgumentParser(
        description="Run the simulated recruitment portal candidate workflow engine."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("input/practice-data.csv"),
        help="Path to input CSV (default: input/practice-data.csv)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for generated workflow outputs (default: output)",
    )
    parser.add_argument(
        "--strict-iso",
        action="store_true",
        help="Treat non-ISO placeholder dates as hard validation failures",
    )
    args = parser.parse_args()
    summary = process_csv(args.input, args.output_dir, strict_iso=args.strict_iso)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
