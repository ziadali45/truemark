"""Time-boxed suppressions for known data-quality defects.

A suppression says "this entity, under this rule, is a known
defect until this date" — a customer who declined email, an
instrument awaiting parts. Evaluation skips suppressed
candidates and counts them, so the run still shows how much
known defect it stepped over. Expiry is mandatory: a
suppression without an end date is just ignoring the rule.
"""

from datetime import date
from typing import NamedTuple

from truemark import records, validation
from truemark.data_quality import get_rule
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store

_COLUMNS = (
    "id, rule_id, entity_id, entity_code, reason, suppressed_by,"
    " suppressed_on, until_on, lifted_by, lifted_on"
)


class Suppression(NamedTuple):
    id: int
    rule_id: int
    entity_id: int
    entity_code: str
    reason: str
    suppressed_by: str
    suppressed_on: date
    until_on: date
    lifted_by: str
    lifted_on: date | None


def suppress(
    store: Store,
    *,
    actor: str,
    rule_id: int,
    entity_id: int,
    entity_code: str,
    reason: str,
    on: str | None = None,
    until_on: str,
) -> Suppression:
    """Suppress one entity under one rule until a stated date."""
    code = validation.require_text("entity_code", entity_code, max_length=64)
    why = validation.require_text("reason", reason, max_length=500)
    day = parse_date("on", on) if on else date.today()
    until = parse_date("until_on", until_on)
    if until < day:
        raise ValidationError("until_on must not precede the suppression date")
    if isinstance(entity_id, bool) or entity_id < 1:
        raise ValidationError("entity_id must be a positive integer")
    fields: dict[str, object] = dict(
        rule_id=rule_id,
        entity_id=entity_id,
        entity_code=code,
        reason=why,
        suppressed_by=actor.strip(),
        suppressed_on=day.isoformat(),
        until_on=until.isoformat(),
    )
    with store.mutation(actor) as actor:
        rule = get_rule(store, rule_id)
        clash = store.query_one(
            "SELECT id FROM data_quality_suppressions WHERE rule_id = ? AND entity_id = ?"
            " AND lifted_on IS NULL AND until_on >= ?",
            (rule_id, entity_id, day.isoformat()),
        )
        if clash is not None:
            raise ConflictError(
                f"{code} is already suppressed under rule {rule.code} (suppression {clash['id']})"
            )
        suppression_id = records.insert_fields(store, "data_quality_suppressions", fields)
        detail = f"{rule.code} {code} until {until.isoformat()}: {why}"
        records.audit_change(
            store, actor, "data_quality_suppression.create", "data_quality_rule", rule_id, detail
        )
    return get_suppression(store, suppression_id)


def get_suppression(store: Store, suppression_id: int) -> Suppression:
    head = (store, Suppression, "data_quality_suppressions", _COLUMNS)
    return records.get_record(*head, suppression_id, "data quality suppression")


def list_suppressions(
    store: Store,
    *,
    rule_id: int | None = None,
    active_as_of: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Suppression]:
    """Suppressions newest first, optionally only those in force."""
    if rule_id is not None:
        get_rule(store, rule_id)
    if active_as_of is None:
        filters = [("rule_id", rule_id)]
        head = (store, Suppression, "data_quality_suppressions", _COLUMNS, filters)
        return records.list_filtered(*head, "id DESC", (limit, offset))
    day = parse_date("active_as_of", active_as_of)
    sql = (
        f"SELECT {_COLUMNS} FROM data_quality_suppressions"
        " WHERE lifted_on IS NULL AND suppressed_on <= ? AND until_on >= ?"
    )
    params: tuple[object, ...] = (day.isoformat(), day.isoformat())
    if rule_id is not None:
        sql += " AND rule_id = ?"
        params = (*params, rule_id)
    return records.list_page(
        store, Suppression, sql + " ORDER BY id DESC", params, page=(limit, offset)
    )


def lift_suppression(
    store: Store, *, actor: str, suppression_id: int, on: str | None = None
) -> Suppression:
    """End a suppression early; the entity is measured again."""
    day = parse_date("on", on) if on else date.today()
    with store.mutation(actor) as actor:
        suppression = get_suppression(store, suppression_id)
        if suppression.lifted_on is not None:
            raise BlockedError(f"suppression {suppression_id} was already lifted")
        if day < suppression.suppressed_on:
            raise ValidationError("on must not precede the suppression date")
        fields = {"lifted_by": actor, "lifted_on": day.isoformat()}
        records.update_fields(store, "data_quality_suppressions", suppression_id, fields)
        detail = f"{suppression.entity_code} suppression lifted"
        records.audit_change(
            store,
            actor,
            "data_quality_suppression.lift",
            "data_quality_rule",
            suppression.rule_id,
            detail,
        )
    return get_suppression(store, suppression_id)
