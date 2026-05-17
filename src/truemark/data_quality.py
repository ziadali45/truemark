"""Data-quality rules engine: rules, evaluation runs and findings.

A rule binds one catalogue check (see ``data_quality_checks``) to
a severity and an age threshold. Evaluating runs every active
rule over the live register in one transaction and stores the
findings, so a run is a dated snapshot the quality review can
work from: findings are acknowledged, resolved with a note, or
waived with a reason, and the next run re-measures from scratch
rather than mutating yesterday's evidence.
"""

from datetime import date
from typing import NamedTuple

from truemark import records, validation
from truemark.data_quality_checks import find_check
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.store import Store

SEVERITIES = ("low", "medium", "high", "critical")
FINDING_STATUSES = ("open", "acknowledged", "resolved", "waived")
_RULE = (
    "id, code, entity_kind, check_kind, severity, threshold_days,"
    " active, created_on, created_by, note"
)
_RUN = "id, as_of, run_on, run_by, rules_evaluated, findings_count, suppressed_count, note"
_FINDING = (
    "id, run_id, rule_id, entity_kind, entity_id, entity_code, severity,"
    " detail, age_days, status, resolution_note, resolved_by, resolved_on"
)


class DataQualityRule(NamedTuple):
    id: int
    code: str
    entity_kind: str
    check_kind: str
    severity: str
    threshold_days: int
    active: bool
    created_on: date
    created_by: str
    note: str


class DataQualityRun(NamedTuple):
    id: int
    as_of: date
    run_on: date
    run_by: str
    rules_evaluated: int
    findings_count: int
    suppressed_count: int
    note: str


class DataQualityFinding(NamedTuple):
    id: int
    run_id: int
    rule_id: int
    entity_kind: str
    entity_id: int
    entity_code: str
    severity: str
    detail: str
    age_days: int | None
    status: str
    resolution_note: str
    resolved_by: str
    resolved_on: date | None


def _validated_threshold(entity_kind: str, check_kind: str, threshold_days: int) -> int:
    spec = find_check(entity_kind, check_kind)
    if isinstance(threshold_days, bool) or not isinstance(threshold_days, int):
        raise ValidationError("threshold_days must be an integer")
    if not 0 <= threshold_days <= 3650:
        raise ValidationError("threshold_days must be between 0 and 3650")
    if not spec.uses_threshold and threshold_days != 0:
        raise ValidationError(f"check {entity_kind}.{check_kind} takes no threshold; pass 0")
    return threshold_days


def create_rule(
    store: Store,
    *,
    actor: str,
    code: str,
    entity_kind: str,
    check_kind: str,
    severity: str = "medium",
    threshold_days: int = 0,
    created_on: str | None = None,
    note: str | None = None,
) -> DataQualityRule:
    """Create one rule; an identical active binding is a conflict."""
    cleaned = validation.require_code("code", code)
    entity = validation.require_text("entity_kind", entity_kind, max_length=32)
    check = validation.require_text("check_kind", check_kind, max_length=64)
    level = validation.require_choice("severity", severity.strip().lower(), SEVERITIES)
    threshold = _validated_threshold(entity, check, threshold_days)
    day = parse_date("created_on", created_on) if created_on else date.today()
    fields: dict[str, object] = {
        "entity_kind": entity,
        "check_kind": check,
        "severity": level,
        "threshold_days": threshold,
        "created_on": day.isoformat(),
        "created_by": actor.strip(),
        "note": validation.optional_text("note", note),
    }
    with store.mutation(actor) as actor:
        clash = store.query_one(
            "SELECT code FROM data_quality_rules WHERE entity_kind = ?"
            " AND check_kind = ? AND threshold_days = ? AND severity = ?",
            (entity, check, threshold, level),
        )
        if clash is not None:
            raise ConflictError(
                f"rule {clash['code']} already binds {entity}.{check}"
                f" at {threshold} days as {level}"
            )
        rule_id = records.create_coded(
            store,
            actor,
            "data_quality_rules",
            "data quality rule",
            "data_quality_rule",
            cleaned,
            fields,
        )
    return get_rule(store, rule_id)


def get_rule(store: Store, rule_id: int) -> DataQualityRule:
    return records.get_record(
        store, DataQualityRule, "data_quality_rules", _RULE, rule_id, "data quality rule"
    )


def get_rule_by_code(store: Store, code: str) -> DataQualityRule:
    return records.get_by_code(
        store, DataQualityRule, "data_quality_rules", _RULE, code, "data quality rule"
    )
