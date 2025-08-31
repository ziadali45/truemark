"""Due list, drift trend and compliance summary for check plans."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_standard
from truemark.check_plans import create_plan, set_plan_active
from truemark.check_report import compliance_summary, due_checks, trend_report
from truemark.check_results import record_result
from truemark.errors import ValidationError
from truemark.store import Store


def _plan(store: Store, code: str = "CHK-GB", interval: int = 30) -> int:
    standard = make_standard(store, code=f"STD-{code}")
    plan = create_plan(
        store,
        actor=ACTOR,
        code=code,
        interval_days=interval,
        acceptance_limit="0.01",
        unit="mm",
        method="gauge block comparison",
        starts_on="2026-12-01",
        standard_id=standard.id,
    )
    return plan.id


def _record(store: Store, plan_id: int, on: str, measured: str) -> None:
    record_result(
        store, actor=ACTOR, plan_id=plan_id, performed_on=on, measured=measured, expected="25"
    )


def test_due_from_plan_start_when_never_passed(store: Store) -> None:
    _plan(store)
    assert due_checks(store, as_of=date(2026, 12, 30)) == []
    due = due_checks(store, as_of=date(2026, 12, 31))
    assert [(row.code, row.state, row.days_overdue) for row in due] == [("CHK-GB", "due", 0)]
    overdue = due_checks(store, as_of=date(2027, 1, 5))
    assert overdue[0].state == "overdue" and overdue[0].days_overdue == 5
    assert overdue[0].last_pass_on is None and overdue[0].target == "standard STD-CHK-GB"
    soon = due_checks(store, as_of=date(2026, 12, 25), within_days=7)
    assert soon[0].state == "due_soon" and soon[0].days_overdue == -6
    with pytest.raises(ValidationError, match="within_days"):
        due_checks(store, as_of=date(2026, 12, 25), within_days=-1)


def test_pass_rearms_interval_failure_does_not(store: Store) -> None:
    plan_id = _plan(store)
    _record(store, plan_id, "2026-12-20", "25.004")
    assert due_checks(store, as_of=date(2027, 1, 18)) == []
    assert due_checks(store, as_of=date(2027, 1, 19))[0].due_on == date(2027, 1, 19)
    _record(store, plan_id, "2027-01-19", "25.03")
    rows = due_checks(store, as_of=date(2027, 1, 20))
    assert rows[0].state == "quarantined" and rows[0].last_pass_on == date(2026, 12, 20)


def test_quarantined_listed_even_inside_interval(store: Store) -> None:
    plan_id = _plan(store, interval=365)
    _record(store, plan_id, "2026-12-02", "25.05")
    rows = due_checks(store, as_of=date(2026, 12, 3))
    assert [row.state for row in rows] == ["quarantined"]


def test_retired_plan_never_due(store: Store) -> None:
    plan_id = _plan(store)
    set_plan_active(store, actor=ACTOR, plan_id=plan_id, active=False)
    assert due_checks(store, as_of=date(2027, 6, 1), within_days=365) == []


def test_trend_drift_and_consecutive_fails(store: Store) -> None:
    plan_id = _plan(store)
    _record(store, plan_id, "2026-12-02", "25.002")
    _record(store, plan_id, "2026-12-09", "25.006")
    _record(store, plan_id, "2026-12-16", "25.02")
    _record(store, plan_id, "2026-12-23", "25.03")
    row = trend_report(store, plan_id=plan_id)[0]
    assert (row.results, row.passes, row.fails) == (4, 2, 2)
    assert row.compliance_pct == Decimal("50.0")
    assert row.first_deviation == Decimal("0.002") and row.last_deviation == Decimal("0.03")
    assert row.drift == Decimal("0.028") and row.max_abs_deviation == Decimal("0.03")
    assert row.mean_deviation == Decimal("0.0145") and row.consecutive_fails == 2
    assert row.quarantined and row.unit == "mm"
    with pytest.raises(ValidationError, match="not found"):
        trend_report(store, plan_id=99)


def test_trend_empty_plan_and_summary(store: Store) -> None:
    _plan(store)
    other = _plan(store, code="CHK-2", interval=7)
    _record(store, other, "2026-12-02", "25.001")
    empty = next(row for row in trend_report(store) if row.code == "CHK-GB")
    assert empty.results == 0 and empty.drift is None and empty.mean_deviation is None
    assert empty.compliance_pct == Decimal("100.0") and empty.consecutive_fails == 0
    summary = compliance_summary(store, as_of=date(2027, 1, 5))
    assert summary.active_plans == 2 and summary.retired_plans == 0
    assert (summary.results, summary.passes, summary.fails) == (1, 1, 0)
    assert summary.compliance_pct == Decimal("100.0") and summary.open_quarantines == 0
    assert summary.overdue_plans == 2 and summary.due_soon_plans == 0
