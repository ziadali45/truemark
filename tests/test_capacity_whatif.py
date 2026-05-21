"""Inverse capacity questions: breakeven, required minutes, demand cut."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_job, make_technician
from truemark.capacity import set_weekly_capacity
from truemark.capacity_sim import create_scenario
from truemark.capacity_whatif import (
    breakeven_multiplier,
    lever_table,
    required_demand_cut_pct,
    required_extra_minutes,
)
from truemark.capacity_whatif_plans import WhatIfPlan, create_plan, get_plan, list_plans
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.store import Store


def _tight_scenario(store: Store) -> int:
    """30 demand minutes in week one against 20 available a week."""
    job = make_job(store, code="JOB-WHATIF")
    assert job.technician_id is not None
    set_weekly_capacity(
        store, actor=ACTOR, technician_id=job.technician_id, weekly_capacity_minutes=20
    )
    scenario = create_scenario(
        store, actor=ACTOR, code="WHATIF-1", starts_on="2027-01-06", horizon_weeks=4
    )
    return scenario.id


def test_breakeven_multiplier_is_exact_at_hundredths(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    result = breakeven_multiplier(store, scenario_id)
    assert result.scenario_code == "WHATIF-1"
    assert result.base_breach_weeks == 1
    assert result.base_final_backlog_minutes == 0
    assert result.breakeven_multiplier == Decimal("0.68")
    assert result.capped is False


def test_required_extra_minutes_clears_every_breach(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    required = required_extra_minutes(store, scenario_id)
    assert required.extra_minutes_per_week == 10
    assert required.already_clear is False and required.unreachable is False
    capped = required_extra_minutes(store, scenario_id, max_extra=5)
    assert capped.unreachable is True and capped.extra_minutes_per_week == 5
    with pytest.raises(ValidationError, match="max_extra must be between"):
        required_extra_minutes(store, scenario_id, max_extra=-1)


def test_required_demand_cut_pct(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    assert required_demand_cut_pct(store, scenario_id) == Decimal("31.7")


def test_lever_table_moves_one_lever_at_a_time(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    rows = {row.lever: row for row in lever_table(store, scenario_id)}
    assert list(rows) == [
        "base",
        "+1 technician",
        "+2 technicians",
        "+10% available",
        "+20% available",
        "-10% demand",
        "-20% demand",
    ]
    assert rows["base"].breach_weeks == 1 and rows["base"].total_demand_minutes == 30
    assert rows["+1 technician"].breach_weeks == 0
    assert rows["+10% available"].breach_weeks == 1
    assert rows["-20% demand"].total_demand_minutes == 24
    assert rows["-20% demand"].breach_weeks == 1
    assert all(row.final_backlog_minutes == 0 for row in rows.values())
    assert all(row.backlog_delta_minutes == 0 for row in rows.values())


def test_clear_scenario_answers_zeroes(store: Store) -> None:
    make_technician(store)
    scenario = create_scenario(
        store, actor=ACTOR, code="ROOMY-1", starts_on="2027-01-06", horizon_weeks=4
    )
    required = required_extra_minutes(store, scenario.id)
    assert required.already_clear is True and required.extra_minutes_per_week == 0
    assert required_demand_cut_pct(store, scenario.id) == Decimal("0")
    breakeven = breakeven_multiplier(store, scenario.id)
    assert breakeven.capped is True and breakeven.breakeven_multiplier == Decimal("10")
    with pytest.raises(NotFoundError, match="capacity scenario not found"):
        breakeven_multiplier(store, 999)


def _plan(store: Store, scenario_id: int, code: str, **levers: object) -> WhatIfPlan:
    fields = {"actor": ACTOR, "code": code, "scenario_id": scenario_id, "name": code}
    return create_plan(store, **{**fields, **levers})  # type: ignore[arg-type]


def test_create_and_list_whatif_plans(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    plan = _plan(store, scenario_id, "PLAN-OT", extra_minutes_per_week=10, created_on="2027-01-07")
    assert plan.status == "draft" and plan.available_pct == Decimal("0")
    assert plan.demand_multiplier is None and plan.decided_on is None
    assert get_plan(store, plan.id) == plan
    other = _plan(store, scenario_id, "PLAN-CUT", demand_multiplier="0.7")
    assert other.demand_multiplier == Decimal("0.7")
    assert plan.name == "PLAN-OT" and plan.extra_minutes_per_week == 10
    assert plan.created_by == ACTOR and plan.decision_note == ""
    uplifted = _plan(store, scenario_id, "PLAN-UP", available_pct="12.5")
    assert uplifted.available_pct == Decimal("12.5")
    assert uplifted.extra_minutes_per_week == 0
    assert uplifted.scenario_id == scenario_id and uplifted.status == "draft"
    assert plan.created_on.isoformat() == "2027-01-07"
    assert other.id > plan.id and uplifted.id > other.id
    listed = list_plans(store, scenario_id=scenario_id, status="draft")
    assert [row.code for row in listed] == ["PLAN-CUT", "PLAN-OT", "PLAN-UP"]
    assert list_plans(store, status="adopted") == []
    with pytest.raises(ValidationError, match="unknown capacity what-if plan status"):
        list_plans(store, status="pending")


def test_create_plan_refuses_empty_or_bad_levers(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    with pytest.raises(ValidationError, match="must move at least one lever"):
        _plan(store, scenario_id, "PLAN-NIL")
    with pytest.raises(ValidationError, match="available_pct must be between"):
        _plan(store, scenario_id, "PLAN-BIG", available_pct="900")
    with pytest.raises(NotFoundError, match="capacity scenario not found"):
        _plan(store, 999, "PLAN-ORPHAN", extra_minutes_per_week=10)
    _plan(store, scenario_id, "PLAN-OT", extra_minutes_per_week=10)
    with pytest.raises(ConflictError, match="code already exists"):
        _plan(store, scenario_id, "PLAN-OT", extra_minutes_per_week=20)
