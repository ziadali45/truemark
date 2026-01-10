"""Measurement data-entry validation rules, per parameter and unit.

A rule states what a reading may look like before acceptance: the
plausible range, the resolution step and the maximum significant
digits. Applied when a reading is recorded on a point carrying
that parameter; refusals are typed and name every violation.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.errors import ConflictError, EntryRuleError, ValidationError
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
    rows = list_filtered(
        store,
        EntryRule,
        "entry_rules",
        _COLUMNS,
        [("parameter", parameter.strip()), ("unit", unit.strip()), ("active", 1)],
        "code",
        (1, 0),
    )
    return rows[0] if rows else None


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


def update_rule(
    store: Store,
    *,
    actor: str,
    rule_id: int,
    minimum: str | None = None,
    maximum: str | None = None,
    resolution: str | None = None,
    sig_digits: int | None = None,
    note: str | None = None,
) -> EntryRule:
    """Revise a rule's bounds/step/digits; omitted fields keep values.

    Passing resolution or sig_digits as empty/zero clears them:
    ``resolution=""`` and ``sig_digits=0`` mean no step/digit limit.
    """
    with store.mutation(actor) as actor:
        rule = get_rule(store, rule_id)
        fields = _validated(
            minimum if minimum is not None else str(rule.range_low),
            maximum if maximum is not None else str(rule.range_high),
            resolution if resolution else _text_or_none(rule.resolution),
            sig_digits if sig_digits else rule.sig_digits,
        )
        if resolution == "":
            fields["resolution"] = None
        if sig_digits == 0:
            fields["sig_digits"] = None
        if note is not None:
            fields["note"] = validation.optional_text("note", note)
        records.update_fields(store, "entry_rules", rule_id, fields)
        records.audit_change(
            store,
            actor,
            "entry_rule.update",
            "entry_rule",
            rule_id,
            f"{rule.code}:{rule.range_low}..{rule.range_high} ->"
            f" {fields['range_low']}..{fields['range_high']}",
        )
    return get_rule(store, rule_id)


def _text_or_none(value: Decimal | None) -> str | None:
    return validation.decimal_text(value) if value is not None else None


class EntryCheck(NamedTuple):
    parameter: str
    unit: str
    value: str
    rule_code: str
    ok: bool
    violations: tuple[str, ...]


def significant_digits(text: str) -> int:
    """Significant digits as entered: 0.0100 has three, 1000 has one."""
    cleaned = text.strip().lstrip("+-")
    if "e" in cleaned or "E" in cleaned:
        cleaned = cleaned.lower().split("e")[0]
    digits = cleaned.replace(".", "").lstrip("0")
    if "." not in cleaned:
        digits = digits.rstrip("0")
    return len(digits) if digits else 1


def check_value(rule: EntryRule, value: str, unit: str) -> EntryCheck:
    """Judge one entered reading against a rule, listing violations."""
    violations: list[str] = []
    if unit.strip() != rule.unit:
        violations.append(f"unit {unit!r} does not match rule unit {rule.unit!r}")
    measured = validation.parse_decimal("value", value)
    if measured < rule.range_low or measured > rule.range_high:
        violations.append(
            f"value {measured} {rule.unit} outside range"
            f" {rule.range_low}..{rule.range_high} {rule.unit}"
        )
    if rule.resolution is not None and measured % rule.resolution != 0:
        violations.append(f"value {measured} is not a multiple of resolution {rule.resolution}")
    if rule.sig_digits is not None and significant_digits(value) > rule.sig_digits:
        violations.append(
            f"value {value} has {significant_digits(value)} significant digits,"
            f" rule allows {rule.sig_digits}"
        )
    return EntryCheck(
        parameter=rule.parameter,
        unit=unit,
        value=value,
        rule_code=rule.code,
        ok=not violations,
        violations=tuple(violations),
    )


def check_entry(store: Store, *, parameter: str, unit: str, value: str) -> EntryCheck:
    """Dry-run a reading against the active rule for its parameter."""
    rule = find_rule(store, parameter, unit)
    if rule is None:
        return EntryCheck(
            parameter, unit, value, "", False, (f"no active entry rule for {parameter} in {unit}",)
        )
    return check_value(rule, value, unit)


def validate_reading(store: Store, *, parameter: str, unit: str, value: str) -> None:
    """Refuse a reading its parameter rule forbids; unchecked if none."""
    if not parameter.strip():
        return
    rule = find_rule(store, parameter, unit)
    if rule is None:
        return
    check = check_value(rule, value, unit)
    if not check.ok:
        raise EntryRuleError(
            f"reading refused by entry rule {rule.code} for {parameter}:"
            f" {'; '.join(check.violations)}"
        )
