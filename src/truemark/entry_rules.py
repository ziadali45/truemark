"""Measurement data-entry validation rules, per parameter and unit.

A rule states what a reading may look like before acceptance: the
plausible range, the resolution step and the maximum significant
digits. Applied when a reading is recorded on a point carrying
that parameter; refusals are typed and name every violation.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark import validation
from truemark.errors import ConflictError, ValidationError
from truemark.records import create_coded, flip_active, get_by_code, get_record, list_filtered
from truemark.store import Store

_COLUMNS = (
    "id, code, parameter, range_low, range_high, unit, resolution, "
    "sig_digits, active, created_by, note"
)


class EntryRule(NamedTuple):
    id: int
    code: str
    parameter: str
    range_low: Decimal
    range_high: Decimal
    unit: str
    resolution: Decimal | None
    sig_digits: int | None
    active: bool
    created_by: str
    note: str


def _validated(
    range_low: str, range_high: str, resolution: str | None, sig_digits: int | None
) -> dict[str, object]:
    low = validation.parse_decimal("range_low", range_low)
    high = validation.parse_decimal("range_high", range_high)
    if high <= low:
        raise ValidationError(f"range_high {high} must exceed range_low {low}")
    step = validation.parse_positive_decimal("resolution", resolution) if resolution else None
    if sig_digits is not None and (isinstance(sig_digits, bool) or not 1 <= sig_digits <= 15):
        raise ValidationError(f"sig_digits must be between 1 and 15, got {sig_digits!r}")
    return {
        "range_low": validation.decimal_text(low),
        "range_high": validation.decimal_text(high),
        "resolution": validation.decimal_text(step) if step is not None else None,
        "sig_digits": sig_digits,
    }


def create_rule(
    store: Store,
    *,
    actor: str,
    code: str,
    parameter: str,
    minimum: str,
    maximum: str,
    unit: str,
    resolution: str | None = None,
    sig_digits: int | None = None,
    note: str = "",
) -> EntryRule:
    code = validation.require_code("code", code)
    parameter = validation.require_text("parameter", parameter, max_length=64)
    fields = _validated(minimum, maximum, resolution, sig_digits)
    fields.update(
        parameter=parameter,
        unit=validation.require_text("unit", unit, max_length=32),
        created_by=actor.strip(),
        note=validation.optional_text("note", note),
    )
    with store.mutation(actor) as actor:
        live = find_rule(store, parameter, str(fields["unit"]))
        if live is not None:
            raise ConflictError(
                f"active entry rule {live.code} already covers {parameter} in {live.unit}"
            )
        rule_id = create_coded(
            store, actor, "entry_rules", "entry rule", "entry_rule", code, fields
        )
    return get_rule(store, rule_id)


def get_rule(store: Store, rule_id: int) -> EntryRule:
    return get_record(store, EntryRule, "entry_rules", _COLUMNS, rule_id, "entry rule")


def get_rule_by_code(store: Store, code: str) -> EntryRule:
    return get_by_code(store, EntryRule, "entry_rules", _COLUMNS, code, "entry rule")


def list_rules(
    store: Store,
    *,
    parameter: str | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[EntryRule]:
    filters = [("parameter", parameter), ("active", 1 if active_only else None)]
    return list_filtered(
        store,
        EntryRule,
        "entry_rules",
        _COLUMNS,
        filters,
        "parameter, unit, code",
        (limit, offset),
    )


def find_rule(store: Store, parameter: str, unit: str) -> EntryRule | None:
    """The active rule for a parameter/unit pair, if one exists."""
    rows = list_rules(store, parameter=parameter.strip(), active_only=True)
    return next((rule for rule in rows if rule.unit == unit.strip()), None)


def set_rule_active(store: Store, *, actor: str, rule_id: int, active: bool) -> EntryRule:
    with store.mutation(actor) as actor:
        rule = get_rule(store, rule_id)
        if active:
            live = find_rule(store, rule.parameter, rule.unit)
            if live is not None and live.id != rule_id:
                raise ConflictError(
                    f"active entry rule {live.code} already covers {rule.parameter} in {rule.unit}"
                )
        flip_active(
            store,
            actor=actor,
            table="entry_rules",
            entity_type="entry_rule",
            entity_id=rule_id,
            code=rule.code,
            current=rule.active,
            active=active,
            action="entry_rule.activate" if active else "entry_rule.deactivate",
            label="entry rule",
        )
    return get_rule(store, rule_id)
