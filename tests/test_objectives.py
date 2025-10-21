"""Quality objectives: definitions, measurements, trend, breaches."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, complete_job, make_customer, make_job, make_nonconformance
from truemark.complaints import receive_complaint
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.objectives import QualityObjective, create_objective, list_objectives
from truemark.objectives_measure import (
    compute_measurement,
    list_measurements,
    record_measurement,
    retire_objective,
)
from truemark.objectives_report import objective_breaches, objective_summary, objective_trend
from truemark.store import Store


def _objective(
    store: Store, code: str = "KPI-1", kind: str = "manual", **over: str
) -> QualityObjective:
    fields = {
        "actor": ACTOR,
        "code": code,
        "name": "Turnaround",
        "metric_kind": kind,
        "direction": "higher",
        "target_value": "95",
        "threshold_value": "90",
        "period": "monthly",
        "owner": "alice",
    }
    fields.update(over)
    return create_objective(store, **fields)  # type: ignore[arg-type]


def _record(store: Store, objective: QualityObjective, start: str, end: str, value: str) -> None:
    record_measurement(
        store,
        actor=ACTOR,
        objective_id=objective.id,
        period_start=start,
        period_end=end,
        value=value,
        recorded_on="2027-01-02",
    )


def _compute(store: Store, objective: QualityObjective, start: str, end: str) -> Decimal:
    measured = compute_measurement(
        store,
        actor=ACTOR,
        objective_id=objective.id,
        start_on=start,
        end_on=end,
        recorded_on="2027-01-05",
    )
    assert measured.source == "computed"
    return measured.value


def test_create_validation(store: Store) -> None:
    with pytest.raises(ValidationError, match="below target"):
        _objective(store, threshold_value="96")
    with pytest.raises(ValidationError, match="higher-is-better"):
        _objective(
            store, kind="on_time_pct", direction="lower", target_value="90", threshold_value="95"
        )
    objective = _objective(store)
    assert objective.target_value == Decimal("95")
    assert [row.code for row in list_objectives(store, active_only=True)] == ["KPI-1"]
    assert not retire_objective(store, actor=ACTOR, objective_id=objective.id).active
    assert list_objectives(store, active_only=True) == []


def test_manual_measurements_and_trend(store: Store) -> None:
    objective = _objective(store)
    _record(store, objective, "2026-10-01", "2026-10-31", "88")
    _record(store, objective, "2026-11-01", "2026-11-30", "93")
    with pytest.raises(ConflictError, match="already measured"):
        _record(store, objective, "2026-11-01", "2026-11-30", "94")
    with pytest.raises(ValidationError, match="first day"):
        _record(store, objective, "2026-12-02", "2026-12-31", "94")
    trend = objective_trend(store, objective.id)
    assert [(row.status, row.delta) for row in trend] == [
        ("breach", None),
        ("warning", Decimal("5")),
    ]
    assert [(row.code, row.status) for row in objective_breaches(store)] == [("KPI-1", "warning")]
    summary = objective_summary(store)
    assert (summary[0].met, summary[0].warning, summary[0].breach) == (0, 1, 1)


def test_computed_on_time_and_counts(store: Store) -> None:
    on_time = _objective(store, code="KPI-OT", kind="on_time_pct", unit="%")
    early, late = make_job(store, code="JOB-EARLY"), make_job(store, code="JOB-LATE")
    complete_job(store, early.id, on=date(2026, 12, 10))
    complete_job(store, late.id, on=date(2026, 12, 20))
    assert _compute(store, on_time, "2026-12-01", "2026-12-31") == Decimal("50.00")
    with pytest.raises(BlockedError, match="compute it"):
        _record(store, on_time, "2027-01-01", "2027-01-31", "99")
    nc = _objective(
        store,
        code="KPI-NC",
        kind="nc_count",
        direction="lower",
        target_value="2",
        threshold_value="5",
    )
    make_nonconformance(store, late.id, code="NC-1")
    assert _compute(store, nc, "2026-12-01", "2026-12-31") == Decimal("1")
    complaints = _objective(
        store,
        code="KPI-CX",
        kind="complaint_count",
        direction="lower",
        target_value="1",
        threshold_value="3",
        period="quarterly",
    )
    customer = make_customer(store, code="CX-CUST")
    receive_complaint(
        store,
        actor=ACTOR,
        code="CMP-1",
        customer_id=customer.id,
        received_on="2026-11-15",
        channel="email",
        category="turnaround",
        description="Slow certificate",
    )
    assert _compute(store, complaints, "2026-10-01", "2026-12-31") == Decimal("1")
    assert len(list_measurements(store, complaints.id)) == 1


def test_missing_objective_is_a_breach_row(store: Store) -> None:
    _objective(store, code="KPI-NEW")
    breaches = objective_breaches(store)
    assert [(row.code, row.status, row.latest_value) for row in breaches] == [
        ("KPI-NEW", "missing", None)
    ]
