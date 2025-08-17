"""Environmental alarm rules and evaluation against readings.

A rule states the bounds one location must stay inside, how
severe a breach is, and how many consecutive breaching readings
open an alarm — a door-open spike should not page anyone, but a
sustained excursion means conditions are no longer controlled.
Evaluation is explicit (CLI leaf or cron): it opens an event at
the sustained count, keeps breach count and detail current while
the excursion continues, and auto-resolves on return to bounds.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.env_alarm_events import SEVERITIES
from truemark.environment import bounded
from truemark.errors import ValidationError
from truemark.records import create_coded, flip_active, get_record, list_filtered
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_positive_int,
    require_text,
)

RULE_COLUMNS = (
    "id, code, location, temp_min_c, temp_max_c, humidity_min_pct, humidity_max_pct, "
    "severity, sustained_count, active, created_by, note"
)


class AlarmRule(NamedTuple):
    id: int
    code: str
    location: str
    temp_min_c: Decimal | None
    temp_max_c: Decimal | None
    humidity_min_pct: Decimal | None
    humidity_max_pct: Decimal | None
    severity: str
    sustained_count: int
    active: bool
    created_by: str
    note: str = ""


def _bound(field: str, value: str | None, low: Decimal, high: Decimal) -> Decimal | None:
    return bounded(field, value, low, high) if value is not None else None


def _ordered(label: str, low: Decimal | None, high: Decimal | None) -> None:
    if low is not None and high is not None and low > high:
        raise ValidationError(f"{label} minimum {low} exceeds maximum {high}")


def create_rule(
    store: Store,
    *,
    actor: str,
    code: str,
    location: str,
    temp_min_c: str | None = None,
    temp_max_c: str | None = None,
    humidity_min_pct: str | None = None,
    humidity_max_pct: str | None = None,
    severity: str = "warning",
    sustained_count: int = 1,
    note: str | None = None,
) -> AlarmRule:
    """State alarm bounds for one location; at least one bound required."""
    cleaned = require_code("code", code)
    temp_low = _bound("temp_min_c", temp_min_c, Decimal(-50), Decimal(80))
    temp_high = _bound("temp_max_c", temp_max_c, Decimal(-50), Decimal(80))
    hum_low = _bound("humidity_min_pct", humidity_min_pct, Decimal(0), Decimal(100))
    hum_high = _bound("humidity_max_pct", humidity_max_pct, Decimal(0), Decimal(100))
    if temp_low is temp_high is hum_low is hum_high is None:
        raise ValidationError("an alarm rule needs at least one temperature or humidity bound")
    _ordered("temperature", temp_low, temp_high)
    _ordered("humidity", hum_low, hum_high)
    fields = {
        "location": require_text("location", location, max_length=100),
        "temp_min_c": decimal_text(temp_low) if temp_low is not None else None,
        "temp_max_c": decimal_text(temp_high) if temp_high is not None else None,
        "humidity_min_pct": decimal_text(hum_low) if hum_low is not None else None,
        "humidity_max_pct": decimal_text(hum_high) if hum_high is not None else None,
        "severity": require_choice("severity", severity.strip().lower(), SEVERITIES),
        "sustained_count": require_positive_int("sustained_count", sustained_count, maximum=100),
        "note": optional_text("note", note),
    }
    with store.mutation(actor) as actor:
        rule_id = create_coded(
            store,
            actor,
            "env_alarm_rules",
            "alarm rule",
            "env_alarm_rule",
            cleaned,
            {**fields, "created_by": actor},
            audit_action="environment.alarm_rule_create",
            audit_detail=f"{cleaned}:{fields['location']}:{fields['severity']}",
        )
    return get_rule(store, rule_id)


def get_rule(store: Store, rule_id: int) -> AlarmRule:
    return get_record(store, AlarmRule, "env_alarm_rules", RULE_COLUMNS, rule_id, "alarm rule")


def list_rules(
    store: Store,
    *,
    location: str | None = None,
    severity: str | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[AlarmRule]:
    filters = [
        ("location", location),
        ("severity", optional_choice("severity", severity, SEVERITIES)),
        ("active", 1 if active_only else None),
    ]
    cols = RULE_COLUMNS
    return list_filtered(
        store, AlarmRule, "env_alarm_rules", cols, filters, "location, code", page=(limit, offset)
    )


def set_rule_active(store: Store, *, actor: str, rule_id: int, active: bool) -> AlarmRule:
    """Retire or revive a rule; live events stay until resolved."""
    with store.mutation(actor) as actor:
        rule = get_rule(store, rule_id)
        flip_active(
            store,
            actor=actor,
            table="env_alarm_rules",
            entity_type="env_alarm_rule",
            entity_id=rule_id,
            code=rule.code,
            current=rule.active,
            active=active,
            action="environment.alarm_rule_activate" if active else "environment.alarm_rule_retire",
            inactive_word="retired",
            label="alarm rule",
        )
    return get_rule(store, rule_id)
