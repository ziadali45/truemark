"""Alarm rules, sustained evaluation, dedupe, ack/resolve, ageing."""

from datetime import date

import pytest

from helpers import ACTOR
from truemark.env_alarm_events import acknowledge_event, alarm_summary, list_events, resolve_event
from truemark.env_alarms import create_rule, evaluate_alarms, list_rules, set_rule_active
from truemark.environment import record_reading
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.store import Store


def _rule(store: Store, sustained: int = 2) -> int:
    rule = create_rule(
        store,
        actor=ACTOR,
        code="ALM-LAB-A",
        location="lab-a",
        temp_max_c="24",
        humidity_max_pct="60",
        severity="critical",
        sustained_count=sustained,
    )
    return rule.id


def _reading(store: Store, on: str, temp: str, humidity: str = "45") -> None:
    record_reading(
        store,
        actor=ACTOR,
        location="lab-a",
        temperature_c=temp,
        humidity_pct=humidity,
        recorded_on=on,
    )


def test_rule_validation(store: Store) -> None:
    with pytest.raises(ValidationError, match="at least one"):
        create_rule(store, actor=ACTOR, code="ALM-X", location="lab-a")
    with pytest.raises(ValidationError, match="exceeds maximum"):
        create_rule(
            store,
            actor=ACTOR,
            code="ALM-Y",
            location="lab-a",
            temp_min_c="25",
            temp_max_c="20",
        )
    with pytest.raises(ValidationError, match="severity"):
        create_rule(
            store,
            actor=ACTOR,
            code="ALM-Z",
            location="lab-a",
            temp_max_c="24",
            severity="loud",
        )
    rule_id = _rule(store)
    assert [rule.code for rule in list_rules(store, location="lab-a")] == ["ALM-LAB-A"]
    assert list_rules(store, severity="warning") == []
    retired = set_rule_active(store, actor=ACTOR, rule_id=rule_id, active=False)
    assert not retired.active and list_rules(store, active_only=True) == []
    with pytest.raises(ConflictError, match="already retired"):
        set_rule_active(store, actor=ACTOR, rule_id=rule_id, active=False)


def test_sustained_count_required_to_open(store: Store) -> None:
    _rule(store, sustained=2)
    _reading(store, "2026-12-01", "26")
    first = evaluate_alarms(store, actor=ACTOR)
    assert (first.opened, first.resolved, first.still_open) == (0, 0, 0)
    _reading(store, "2026-12-02", "25.5")
    second = evaluate_alarms(store, actor=ACTOR)
    assert second.opened == 1 and second.events[0].status == "open"
    assert second.events[0].breach_count == 2 and second.events[0].opened_on == date(2026, 12, 2)
    assert "above alarm maximum 24" in second.events[0].detail


def test_evaluation_dedupes_and_refreshes(store: Store) -> None:
    _rule(store, sustained=1)
    _reading(store, "2026-12-01", "26")
    evaluate_alarms(store, actor=ACTOR)
    again = evaluate_alarms(store, actor=ACTOR)
    assert again.opened == 0 and again.still_open == 1
    _reading(store, "2026-12-02", "27", humidity="70")
    refreshed = evaluate_alarms(store, actor=ACTOR)
    assert refreshed.opened == 0 and len(list_events(store, status="open")) == 1
    event = list_events(store, status="open")[0]
    assert event.breach_count == 2 and "humidity_pct 70" in event.detail


def test_auto_resolve_when_back_in_bounds(store: Store) -> None:
    _rule(store, sustained=1)
    _reading(store, "2026-12-01", "26")
    evaluate_alarms(store, actor=ACTOR)
    _reading(store, "2026-12-02", "21")
    result = evaluate_alarms(store, actor=ACTOR)
    assert result.resolved == 1 and result.events[0].resolution == "auto"
    assert result.events[0].resolved_on == date(2026, 12, 2)
    assert list_events(store, status="open") == []
    assert evaluate_alarms(store, actor=ACTOR).resolved == 0


def test_acknowledge_then_manual_resolve(store: Store) -> None:
    _rule(store, sustained=1)
    _reading(store, "2026-12-01", "26")
    event = evaluate_alarms(store, actor=ACTOR).events[0]
    with pytest.raises(ValidationError, match="before opened_on"):
        acknowledge_event(store, actor="bob", event_id=event.id, on="2026-11-30")
    acked = acknowledge_event(store, actor="bob", event_id=event.id, on="2026-12-01")
    assert acked.status == "acknowledged" and acked.acknowledged_by == "bob"
    with pytest.raises(InvalidTransitionError, match="not open"):
        acknowledge_event(store, actor="bob", event_id=event.id, on="2026-12-01")
    with pytest.raises(ValidationError, match="note"):
        resolve_event(store, actor="bob", event_id=event.id, on="2026-12-02", note=" ")
    resolved = resolve_event(
        store,
        actor="bob",
        event_id=event.id,
        on="2026-12-02",
        note="HVAC fault isolated, room emptied",
    )
    assert resolved.resolution == "manual" and resolved.note.startswith("HVAC")
    with pytest.raises(InvalidTransitionError, match="already resolved"):
        resolve_event(store, actor="bob", event_id=event.id, on="2026-12-03", note="again")


def test_no_readings_and_location_filter(store: Store) -> None:
    _rule(store, sustained=1)
    assert evaluate_alarms(store, actor=ACTOR).opened == 0
    _reading(store, "2026-12-01", "26")
    assert evaluate_alarms(store, actor=ACTOR, location="lab-b").opened == 0
    assert evaluate_alarms(store, actor=ACTOR, as_of=date(2026, 11, 30)).opened == 0
    assert evaluate_alarms(store, actor=ACTOR, location="lab-a").opened == 1


def test_alarm_ageing_summary(store: Store) -> None:
    _rule(store, sustained=1)
    _reading(store, "2026-11-01", "26")
    evaluate_alarms(store, actor=ACTOR)
    summary = alarm_summary(store, as_of=date(2026, 12, 20))
    rows = {(row.dimension, row.bucket): row for row in summary}
    assert rows[("severity", "critical")].events == 1
    assert rows[("severity", "warning")].events == 0
    assert rows[("location", "lab-a")].oldest_opened_on == date(2026, 11, 1)
    assert rows[("age", "over 30 days")].events == 1 and rows[("age", "today")].events == 0
    assert rows[("status", "resolved")].events == 0
