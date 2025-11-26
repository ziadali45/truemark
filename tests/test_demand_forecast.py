"""Demand forecasting by procedure from monthly job history."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, seeded_instrument
from truemark.demand_forecast import generate_forecast, get_forecast
from truemark.demand_history import expected_for, monthly_history
from truemark.demand_report import (
    approve_forecast,
    forecast_lines,
    forecast_summary,
    list_forecasts,
    period_demand,
)
from truemark.errors import BlockedError, ValidationError
from truemark.jobs import apply_procedure, create_job
from truemark.procedures import add_procedure_point, create_procedure
from truemark.store import Store


def seed_history(store: Store) -> int:
    procedure = create_procedure(
        store,
        actor=ACTOR,
        code="PROC-CAL",
        name="Caliper calibration",
        instrument_type="caliper",
        required_competency=3,
    )
    add_procedure_point(
        store,
        actor=ACTOR,
        procedure_id=procedure.id,
        label="P1",
        nominal="10",
        unit="mm",
        tolerance_plus="0.5",
        tolerance_minus="0.5",
        uncertainty="0.1",
    )
    instrument = seeded_instrument(store)
    # Oct: 1 job, Nov: 2 jobs, Dec is the incomplete current month.
    for index, received in enumerate(("2026-10-05", "2026-11-03", "2026-11-20")):
        job = create_job(
            store,
            actor=ACTOR,
            code=f"JOB-{index + 1}",
            instrument_id=instrument.id,
            received_on=received,
        )
        apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
    return procedure.id


def make_forecast(store: Store, code: str = "FC-1", horizon: int = 2, on: str = "2026-12-16"):
    """The one forecast call: two history months from mid-December."""
    return generate_forecast(
        store,
        actor=ACTOR,
        code=code,
        generated_on=on,
        horizon_months=horizon,
        history_months=2,
    )


def test_expected_for_trend_and_band() -> None:
    expected, low, high = expected_for([0, 2, 4], months_ahead=1)
    assert expected == Decimal("4.00")
    assert low == Decimal("2.00") and high == Decimal("6.00")
    assert expected_for([], months_ahead=1) == (Decimal(0), Decimal(0), Decimal(0))
    flat, _, _ = expected_for([3, 3, 3], months_ahead=6)
    assert flat == Decimal("3.00")


def test_generate_and_approve_forecast(store: Store) -> None:
    procedure_id = seed_history(store)
    assert monthly_history(store, procedure_id, as_of=date(2026, 12, 16), history_months=2) == [
        1,
        2,
    ]
    forecast = make_forecast(store)
    assert forecast.status == "draft"
    lines = forecast_lines(store, forecast.id, procedure_id=procedure_id)
    assert [line.period for line in lines] == ["2027-01", "2027-02"]
    # Mean 1.5, trend +1/month: Jan 2.50, Feb 3.50; band spread 0.5.
    assert [line.expected_jobs for line in lines] == [Decimal("2.50"), Decimal("3.50")]
    assert lines[0].low_jobs == Decimal("2.00") and lines[0].high_jobs == Decimal("3.00")
    assert lines[0].basis_jobs == 3
    assert lines[0].expected_minutes == 150
    summary = forecast_summary(store, forecast.id)
    assert (summary.procedures, summary.periods) == (1, 2)
    assert summary.expected_jobs == Decimal("6.00") and summary.expected_minutes == 360
    periods = period_demand(store, forecast.id)
    assert [row.period for row in periods] == ["2027-01", "2027-02"]
    approved = approve_forecast(store, actor=ACTOR, forecast_id=forecast.id)
    assert approved.status == "approved"
    with pytest.raises(BlockedError):
        approve_forecast(store, actor=ACTOR, forecast_id=forecast.id)
    second = make_forecast(store, code="FC-2", horizon=1, on="2026-12-17")
    approve_forecast(store, actor=ACTOR, forecast_id=second.id)
    assert get_forecast(store, forecast.id).status == "superseded"
    assert [row.code for row in list_forecasts(store, status="approved")] == ["FC-2"]


def test_generate_forecast_validation(store: Store) -> None:
    with pytest.raises(ValidationError):
        generate_forecast(store, actor=ACTOR, code="FC-0", generated_on="2026-12-16")
    seed_history(store)
    with pytest.raises(ValidationError):
        generate_forecast(
            store, actor=ACTOR, code="FC-0", generated_on="2026-12-16", horizon_months=25
        )
    with pytest.raises(ValidationError):
        generate_forecast(
            store, actor=ACTOR, code="FC-0", generated_on="2026-12-16", history_months=0
        )
