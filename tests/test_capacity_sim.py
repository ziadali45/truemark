"""Capacity scenarios: backlog carry-over, levers, compare, sensitivity."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from helpers import ACTOR, make_job, make_technician
from truemark.capacity import set_weekly_capacity
from truemark.capacity_sim import (
    compare_runs,
    create_scenario,
    get_scenario,
    list_runs,
    list_scenarios,
    run_scenario,
    run_weeks,
    sensitivity,
    simulate_weeks,
)
from truemark.demand_forecast import generate_forecast
from truemark.errors import ValidationError
from truemark.procedures import create_procedure
from truemark.roster import record_holiday
from truemark.store import Store


def _scenario(store: Store, code: str = "SIM-1", **extra: Any) -> Any:
    fields = {"actor": ACTOR, "code": code, "starts_on": "2027-01-06", "horizon_weeks": 4}
    return create_scenario(store, **{**fields, **extra})


def test_simulate_weeks_carries_backlog_forward() -> None:
    inputs = [(date(2027, 1, 4), 100, 60), (date(2027, 1, 11), 0, 60), (date(2027, 1, 18), 10, 0)]
    weeks = simulate_weeks(inputs, Decimal("1"))
    assert [(w.demand_minutes, w.backlog_minutes, w.breach) for w in weeks] == [
        (100, 40, True),
        (0, 0, False),
        (10, 10, True),
    ]
    assert weeks[0].utilisation_pct == Decimal("166.7")
    assert weeks[2].utilisation_pct is None
    doubled = simulate_weeks(inputs, Decimal("2"))
    assert doubled[0].demand_minutes == 200 and doubled[1].backlog_minutes == 80


def test_open_jobs_scenario_with_levers_and_holiday(store: Store) -> None:
    job = make_job(store, code="JOB-SIM")
    fields = {"actor": ACTOR, "technician_id": job.technician_id, "weekly_capacity_minutes": 20}
    set_weekly_capacity(store, **fields)
    record_holiday(store, actor=ACTOR, holiday_on="2027-01-04", name="New year break")
    scenario = _scenario(store)
    assert scenario.starts_on == date(2027, 1, 4)  # snapped to Monday
    run = run_scenario(store, actor=ACTOR, scenario_id=scenario.id, run_on="2027-01-02")
    weeks = run_weeks(store, run.id)
    # Open job estimate is 30 minutes (no procedure, no points); week one
    # loses Monday to the holiday, so 20 * 4/5 = 16 rostered minutes.
    assert weeks[0].demand_minutes == 30 and weeks[0].available_minutes == 16
    assert weeks[0].backlog_minutes == 14 and weeks[0].breach
    assert weeks[1].backlog_minutes == 0 and run.breach_weeks == 1
    assert run.final_backlog_minutes == 0 and run.required_extra_fte == 0
    levers = {"extra_technicians": 1, "extra_minutes_per_week": 100, "overtime_pct": "50"}
    boosted = _scenario(store, code="SIM-2", **levers)
    boosted_run = run_scenario(store, actor=ACTOR, scenario_id=boosted.id, run_on="2027-01-02")
    assert run_weeks(store, boosted_run.id)[0].available_minutes == 16 + 8 + 100
    assert boosted_run.breach_weeks == 0
    comparison = compare_runs(store, run.id, boosted_run.id)
    assert comparison.breach_weeks_delta == -1 and "less backlog" not in comparison.verdict
    assert "fewer weeks" in comparison.verdict
    assert [s.code for s in list_scenarios(store)] == ["SIM-1", "SIM-2"]
    assert get_scenario(store, scenario.id).code == "SIM-1"
    assert [r.id for r in list_runs(store, scenario.id)] == [run.id]


def test_sensitivity_and_multiplier_override(store: Store) -> None:
    job = make_job(store, code="JOB-SENS")
    fields = {"actor": ACTOR, "technician_id": job.technician_id, "weekly_capacity_minutes": 10}
    set_weekly_capacity(store, **fields)
    scenario = _scenario(store, horizon_weeks=2)
    rows = sensitivity(store, scenario.id, ["1", "2", "4"])
    assert [row.total_demand_minutes for row in rows] == [30, 60, 120]
    assert rows[0].final_backlog_minutes == 10 and rows[2].final_backlog_minutes == 100
    assert rows[2].breach_weeks == 2 and rows[2].required_extra_fte > rows[0].required_extra_fte
    assert list_runs(store, scenario.id) == []  # sensitivity saves nothing
    run = run_scenario(store, actor=ACTOR, scenario_id=scenario.id, multiplier="2")
    assert run.demand_multiplier == Decimal("2") and run.total_demand_minutes == 60
    with pytest.raises(ValidationError, match="at least one"):
        sensitivity(store, scenario.id, [])
    with pytest.raises(ValidationError, match="above 0"):
        sensitivity(store, scenario.id, ["0"])
    with pytest.raises(ValidationError, match="two different"):
        compare_runs(store, run.id, run.id)


def test_forecast_demand_source(store: Store) -> None:
    make_technician(store)
    proc = {"actor": ACTOR, "code": "PROC-SIM", "name": "Sim procedure"}
    create_procedure(store, instrument_type="caliper", required_competency=3, **proc)
    fc = {"actor": ACTOR, "code": "FC-SIM", "generated_on": "2026-12-16"}
    forecast = generate_forecast(store, horizon_months=2, history_months=2, **fc)
    extra = {"demand_source": "forecast", "forecast_id": forecast.id, "horizon_weeks": 2}
    scenario = _scenario(store, code="SIM-FC", starts_on="2027-01-04", **extra)
    run = run_scenario(store, actor=ACTOR, scenario_id=scenario.id, run_on="2026-12-20")
    weeks = run_weeks(store, run.id)
    assert len(weeks) == 2 and all(week.available_minutes == 2400 for week in weeks)
    assert run.total_available_minutes == 4800


def test_scenario_validation(store: Store) -> None:
    with pytest.raises(ValidationError, match="horizon_weeks"):
        _scenario(store, horizon_weeks=0)
    with pytest.raises(ValidationError, match="demand_multiplier"):
        _scenario(store, demand_multiplier="0")
    with pytest.raises(ValidationError, match="overtime_pct"):
        _scenario(store, overtime_pct="101")
    with pytest.raises(ValidationError, match="extra_minutes_per_week"):
        _scenario(store, extra_technicians=2)
    with pytest.raises(ValidationError, match="requires forecast_id"):
        _scenario(store, demand_source="forecast")
    with pytest.raises(ValidationError, match="takes no forecast_id"):
        _scenario(store, forecast_id=1)
    with pytest.raises(ValidationError, match="demand_source"):
        _scenario(store, demand_source="guesswork")


def test_compare_verdicts_and_remaining_validation(store: Store) -> None:
    job = make_job(store, code="JOB-CMP")
    fields = {"actor": ACTOR, "technician_id": job.technician_id, "weekly_capacity_minutes": 10}
    set_weekly_capacity(store, **fields)
    scenario = _scenario(store, horizon_weeks=2)
    light = run_scenario(store, actor=ACTOR, scenario_id=scenario.id, multiplier="1")
    heavy = run_scenario(store, actor=ACTOR, scenario_id=scenario.id, multiplier="4")
    assert "more backlog" in compare_runs(store, light.id, heavy.id).verdict
    assert "less backlog" in compare_runs(store, heavy.id, light.id).verdict
    with pytest.raises(ValidationError, match="must not be negative"):
        _scenario(store, code="SIM-NEG", extra_technicians=-1)
    with pytest.raises(ValidationError, match="multiplier must"):
        run_scenario(store, actor=ACTOR, scenario_id=scenario.id, multiplier="0")
    with pytest.raises(ValidationError, match="at most 20"):
        sensitivity(store, scenario.id, ["1"] * 21)
