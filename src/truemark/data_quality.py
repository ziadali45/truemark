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
from truemark.data_quality_checks import Candidate, find_check, run_check
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store

SEVERITIES = ("low", "medium", "high", "critical")
FINDING_STATUSES = ("open", "acknowledged", "resolved", "waived")
_RULE = (
    "id, code, entity_kind, check_kind, severity, threshold_days,"
    " active, created_on, created_by, note"
)
_RUN = "id, as_of, run_on, run_by, rules_evaluated, findings_count, suppressed_count, note"
FINDING_COLUMNS = (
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


def _severity(value: str) -> str:
    return validation.require_choice("severity", value.strip().lower(), SEVERITIES)


def _binding_holder(
    store: Store, entity: str, check: str, threshold: int, level: str, exclude_id: int = 0
) -> str | None:
    """Code of the rule already holding this exact binding, if any."""
    row = store.query_one(
        "SELECT code FROM data_quality_rules WHERE entity_kind = ? AND check_kind = ?"
        " AND threshold_days = ? AND severity = ? AND id != ?",
        (entity, check, threshold, level, exclude_id),
    )
    return str(row["code"]) if row is not None else None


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
    level = _severity(severity)
    threshold = _validated_threshold(entity, check, threshold_days)
    day = parse_date("created_on", created_on) if created_on else date.today()
    fields: dict[str, object] = dict(
        entity_kind=entity,
        check_kind=check,
        severity=level,
        threshold_days=threshold,
        created_on=day.isoformat(),
        created_by=actor.strip(),
        note=validation.optional_text("note", note),
    )
    with store.mutation(actor) as actor:
        holder = _binding_holder(store, entity, check, threshold, level)
        if holder is not None:
            raise ConflictError(
                f"rule {holder} already binds {entity}.{check} at {threshold} days as {level}"
            )
        head = (store, actor, "data_quality_rules", "data quality rule", "data_quality_rule")
        rule_id = records.create_coded(*head, cleaned, fields)
    return get_rule(store, rule_id)


def get_rule(store: Store, rule_id: int) -> DataQualityRule:
    return records.get_record(
        store, DataQualityRule, "data_quality_rules", _RULE, rule_id, "data quality rule"
    )


def get_rule_by_code(store: Store, code: str) -> DataQualityRule:
    return records.get_by_code(
        store, DataQualityRule, "data_quality_rules", _RULE, code, "data quality rule"
    )


def list_rules(
    store: Store,
    *,
    entity_kind: str | None = None,
    severity: str | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[DataQualityRule]:
    """Rules in code order, optionally narrowed to one slice."""
    level = _severity(severity) if severity is not None else None
    filters = [
        ("entity_kind", entity_kind.strip() if entity_kind else None),
        ("severity", level),
        ("active", 1 if active_only else None),
    ]
    return records.list_filtered(
        store, DataQualityRule, "data_quality_rules", _RULE, filters, "code", (limit, offset)
    )


def set_rule_active(store: Store, *, actor: str, rule_id: int, active: bool) -> DataQualityRule:
    """Switch a rule in or out of evaluation, audited either way."""
    with store.mutation(actor) as actor:
        rule = get_rule(store, rule_id)
        action = "data_quality_rule.activate" if active else "data_quality_rule.deactivate"
        records.flip_active(
            store,
            actor=actor,
            table="data_quality_rules",
            entity_type="data_quality_rule",
            entity_id=rule_id,
            code=rule.code,
            current=rule.active,
            active=active,
            action=action,
            label="data quality rule",
        )
    return get_rule(store, rule_id)


def retune_rule(
    store: Store,
    *,
    actor: str,
    rule_id: int,
    severity: str | None = None,
    threshold_days: int | None = None,
    note: str | None = None,
) -> DataQualityRule:
    """Retune severity/threshold/note; the binding identity is fixed.

    Changing what a rule measures would rewrite the meaning of
    its past findings, so entity and check never move here: a
    different check is a different rule with its own history.
    """
    with store.mutation(actor) as actor:
        rule = get_rule(store, rule_id)
        level = _severity(severity) if severity is not None else rule.severity
        threshold = rule.threshold_days
        if threshold_days is not None:
            threshold = _validated_threshold(rule.entity_kind, rule.check_kind, threshold_days)
        if level == rule.severity and threshold == rule.threshold_days and note is None:
            raise ConflictError(f"rule {rule.code} is unchanged")
        holder = _binding_holder(
            store, rule.entity_kind, rule.check_kind, threshold, level, rule_id
        )
        if holder is not None:
            raise ConflictError(f"rule {holder} already holds that binding")
        fields: dict[str, object] = {"severity": level, "threshold_days": threshold}
        if note is not None:
            fields["note"] = validation.optional_text("note", note)
        records.update_fields(store, "data_quality_rules", rule_id, fields)
        detail = f"{rule.code}: {rule.severity}/{rule.threshold_days}d -> {level}/{threshold}d"
        records.audit_change(
            store, actor, "data_quality_rule.update", "data_quality_rule", rule_id, detail
        )
    return get_rule(store, rule_id)


def preview_rule(store: Store, rule_id: int, *, as_of: str | None = None) -> list[Candidate]:
    """What one rule would flag today, without storing a run."""
    rule = get_rule(store, rule_id)
    day = parse_date("as_of", as_of) if as_of else date.today()
    spec = find_check(rule.entity_kind, rule.check_kind)
    return run_check(store, spec, as_of=day, threshold_days=rule.threshold_days)


def _suppressed_keys(store: Store, as_of: date) -> set[tuple[int, int]]:
    """(rule_id, entity_id) pairs under an in-force suppression."""
    rows = store.query_all(
        "SELECT rule_id, entity_id FROM data_quality_suppressions"
        " WHERE lifted_on IS NULL AND suppressed_on <= ? AND until_on >= ?",
        (as_of.isoformat(), as_of.isoformat()),
    )
    return {(int(row["rule_id"]), int(row["entity_id"])) for row in rows}


def evaluate(
    store: Store,
    *,
    actor: str,
    as_of: str | None = None,
    run_on: str | None = None,
    note: str | None = None,
) -> DataQualityRun:
    """Run every active rule and store the findings as one snapshot.

    The whole evaluation is one transaction: a rule that fails
    mid-run leaves no partial snapshot behind, because a half
    run read as a clean bill of health is worse than no run.
    """
    day = parse_date("as_of", as_of) if as_of else date.today()
    ran = parse_date("run_on", run_on) if run_on else day
    if ran < day:
        raise ValidationError("run_on must not precede as_of")
    rules = list_rules(store, active_only=True)
    if not rules:
        raise BlockedError("no active data-quality rules to evaluate")
    suppressed = _suppressed_keys(store, day)
    gathered: list[tuple[DataQualityRule, Candidate]] = []
    skipped = 0
    for rule in rules:
        spec = find_check(rule.entity_kind, rule.check_kind)
        for candidate in run_check(store, spec, as_of=day, threshold_days=rule.threshold_days):
            if (rule.id, candidate.entity_id) in suppressed:
                skipped += 1
            else:
                gathered.append((rule, candidate))
    fields: dict[str, object] = dict(
        as_of=day.isoformat(),
        run_on=ran.isoformat(),
        run_by=actor.strip(),
        rules_evaluated=len(rules),
        findings_count=len(gathered),
        suppressed_count=skipped,
        note=validation.optional_text("note", note),
    )
    with store.mutation(actor) as actor:
        run_id = records.insert_fields(store, "data_quality_runs", fields)
        for rule, candidate in gathered:
            row: dict[str, object] = dict(
                run_id=run_id,
                rule_id=rule.id,
                entity_kind=candidate.entity_kind,
                entity_id=candidate.entity_id,
                entity_code=candidate.entity_code,
                severity=rule.severity,
                detail=candidate.detail,
                age_days=candidate.age_days,
            )
            records.insert_fields(store, "data_quality_findings", row)
        detail = f"{len(rules)} rules, {len(gathered)} findings as of {day.isoformat()}"
        records.audit_change(
            store, actor, "data_quality_run.create", "data_quality_run", run_id, detail
        )
    return get_run(store, run_id)


def get_run(store: Store, run_id: int) -> DataQualityRun:
    return records.get_record(
        store, DataQualityRun, "data_quality_runs", _RUN, run_id, "data quality run"
    )


def list_runs(store: Store, *, limit: int | None = None, offset: int = 0) -> list[DataQualityRun]:
    """Evaluation runs, newest first."""
    return records.list_filtered(
        store, DataQualityRun, "data_quality_runs", _RUN, [], "id DESC", (limit, offset)
    )


def latest_run(store: Store) -> DataQualityRun | None:
    runs = list_runs(store, limit=1)
    return runs[0] if runs else None
