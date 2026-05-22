"""Inverse capacity questions: breakeven, required minutes, demand cut."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_job, make_technician
from truemark.capacity import set_weekly_capacity
from truemark.capacity_ramp import latest_start, ramp_outcome, ramp_weeks_detail
from truemark.capacity_sim import create_scenario
from truemark.capacity_whatif import (
    breakeven_multiplier,
    lever_table,
    required_demand_cut_pct,
    required_extra_minutes,
)
from truemark.capacity_whatif_plans import (
    WhatIfPlan,
    adopt_plan,
    compare_plans,
    create_plan,
    discard_plan,
    evaluate_plan,
    get_plan,
    list_plans,
)
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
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


def test_evaluate_plan_reports_delta_against_base(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    overtime = _plan(store, scenario_id, "PLAN-OT", extra_minutes_per_week=10)
    evaluated = evaluate_plan(store, overtime.id)
    assert evaluated.clears is True and evaluated.breach_weeks == 0
    assert evaluated.breach_delta_weeks == -1
    assert evaluated.total_demand_minutes == 30
    weak = _plan(store, scenario_id, "PLAN-WEAK", available_pct="10")
    weak_eval = evaluate_plan(store, weak.id)
    assert weak_eval.clears is False and weak_eval.breach_weeks == 1
    cut = _plan(store, scenario_id, "PLAN-CUT", demand_multiplier="0.6")
    cut_eval = evaluate_plan(store, cut.id)
    assert cut_eval.total_demand_minutes == 18 and cut_eval.clears is True
    compared = compare_plans(store, scenario_id)
    assert [row.plan_code for row in compared] == ["PLAN-CUT", "PLAN-OT", "PLAN-WEAK"]
    assert evaluated.plan_code == "PLAN-OT" and evaluated.scenario_id == scenario_id
    assert evaluated.final_backlog_minutes == 0
    assert evaluated.backlog_delta_minutes == 0
    assert weak_eval.peak_utilisation_pct > evaluated.peak_utilisation_pct
    assert cut_eval.breach_delta_weeks == -1 and cut_eval.clears is True
    assert compared[0].clears is True and compared[-1].clears is False
    with pytest.raises(NotFoundError, match="capacity what-if plan not found"):
        evaluate_plan(store, 999)


def test_adopt_and_discard_plan_decisions(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    plan = _plan(store, scenario_id, "PLAN-OT", extra_minutes_per_week=10, created_on="2027-01-07")
    with pytest.raises(ValidationError, match="must not precede"):
        adopt_plan(store, actor=ACTOR, plan_id=plan.id, on="2027-01-06", note="early")
    adopted = adopt_plan(
        store, actor=ACTOR, plan_id=plan.id, on="2027-01-08", note="clears week one"
    )
    assert adopted.status == "adopted" and adopted.decision_note == "clears week one"
    assert adopted.decided_on is not None and adopted.decided_on.isoformat() == "2027-01-08"
    with pytest.raises(BlockedError, match="already adopted"):
        discard_plan(store, actor=ACTOR, plan_id=plan.id, note="changed mind")
    weak = _plan(store, scenario_id, "PLAN-WEAK", available_pct="10")
    discarded = discard_plan(store, actor=ACTOR, plan_id=weak.id, note="not enough")
    assert discarded.status == "discarded"
    compared = compare_plans(store, scenario_id)
    assert [row.plan_code for row in compared] == ["PLAN-OT"]
    assert discarded.decision_note == "not enough"
    assert discarded.decided_on is not None
    assert list_plans(store, status="adopted")[0].code == "PLAN-OT"
    assert list_plans(store, status="discarded")[0].code == "PLAN-WEAK"
    assert evaluate_plan(store, plan.id).clears is True
    assert evaluate_plan(store, weak.id).breach_weeks == 1
    assert adopted.decided_on is not None and discarded.decided_on is not None
    assert adopted.decided_on.isoformat() == "2027-01-08"
    assert get_plan(store, weak.id).status == "discarded"


def test_staffing_ramp_grows_into_full_minutes(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    instant = ramp_outcome(store, scenario_id, start_week=1, ramp_weeks=1, full_extra_minutes=10)
    assert instant.clears is True and instant.total_extra_minutes == 40
    gradual = ramp_outcome(store, scenario_id, start_week=1, ramp_weeks=2, full_extra_minutes=10)
    assert gradual.clears is False and gradual.breach_weeks == 1
    assert gradual.peak_backlog_minutes == 5 and gradual.final_backlog_minutes == 0
    detail = ramp_weeks_detail(
        store, scenario_id, start_week=2, ramp_weeks=2, full_extra_minutes=10
    )
    assert [week.extra_minutes for week in detail] == [0, 5, 10, 10]
    assert detail[0].breach is True and detail[1].backlog_minutes == 0


def test_latest_start_and_ramp_validation(store: Store) -> None:
    scenario_id = _tight_scenario(store)
    latest = latest_start(store, scenario_id, ramp_weeks=1, full_extra_minutes=10)
    assert latest is not None and latest.start_week == 1 and latest.clears is True
    assert latest_start(store, scenario_id, ramp_weeks=1, full_extra_minutes=5) is None
    with pytest.raises(ValidationError, match="start_week"):
        ramp_outcome(store, scenario_id, start_week=9, ramp_weeks=1, full_extra_minutes=10)
    with pytest.raises(ValidationError, match="ramp_weeks"):
        ramp_outcome(store, scenario_id, start_week=1, ramp_weeks=0, full_extra_minutes=10)
    with pytest.raises(ValidationError, match="full_extra_minutes"):
        ramp_outcome(store, scenario_id, start_week=1, ramp_weeks=1, full_extra_minutes=0)
