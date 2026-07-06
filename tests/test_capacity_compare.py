"""Scenario comparison: winner on coping, ranking best first."""

import pytest

from helpers import ACTOR, make_job
from truemark.capacity import set_weekly_capacity
from truemark.capacity_compare import (
    backlog_ageing,
    compare_scenarios,
    headroom_ranking,
    lever_dependence,
    peak_weeks,
    plan_effectiveness,
    plan_portfolio,
    portfolio_summary,
    scenario_ranking,
    sensitivity_comparison,
    slack_profile,
    utilisation_stability,
    week_by_week,
    winner_flip_point,
)
from truemark.capacity_sim import create_scenario
from truemark.capacity_whatif_plans import create_plan
from truemark.errors import ValidationError
from truemark.store import Store


def seed_scenarios(store: Store) -> tuple[int, int]:
    job = make_job(store, code="JOB-COMPARE")
    assert job.technician_id is not None
    set_weekly_capacity(
        store, actor=ACTOR, technician_id=job.technician_id, weekly_capacity_minutes=20
    )
    tight = create_scenario(
        store, actor=ACTOR, code="CAP-TIGHT", starts_on="2027-01-06", horizon_weeks=4
    )
    staffed = create_scenario(
        store,
        actor=ACTOR,
        code="CAP-STAFFED",
        starts_on="2027-01-06",
        horizon_weeks=4,
        extra_technicians=1,
        extra_minutes_per_week=2400,
    )
    return tight.id, staffed.id


def test_compare_names_clearing_scenario_winner(store: Store) -> None:
    tight_id, staffed_id = seed_scenarios(store)
    comparison = compare_scenarios(store, tight_id, staffed_id)
    assert comparison.winner == "CAP-STAFFED"
    assert "clears every week" in comparison.verdict
    assert comparison.available_delta_minutes > 0
    assert comparison.breach_weeks_delta == -1
    reverse = compare_scenarios(store, staffed_id, tight_id)
    assert reverse.winner == "CAP-STAFFED"
    assert reverse.breach_weeks_delta == 1


def test_compare_refuses_same_scenario(store: Store) -> None:
    tight_id, _staffed_id = seed_scenarios(store)
    with pytest.raises(ValidationError, match="two different"):
        compare_scenarios(store, tight_id, tight_id)


def test_ranking_puts_clearing_scenario_first(store: Store) -> None:
    seed_scenarios(store)
    ranking = scenario_ranking(store)
    assert [row.code for row in ranking] == ["CAP-STAFFED", "CAP-TIGHT"]
    assert ranking[0].clears is True
    assert ranking[1].breach_weeks == 1
    with pytest.raises(ValidationError, match="limit"):
        scenario_ranking(store, limit=0)


def test_week_by_week_aligns_backlog_paths(store: Store) -> None:
    tight_id, staffed_id = seed_scenarios(store)
    rows = week_by_week(store, tight_id, staffed_id)
    assert len(rows) == 4
    assert rows[0].left_backlog_minutes == 10
    assert rows[0].right_backlog_minutes == 0
    assert rows[0].backlog_delta_minutes == -10
    assert rows[0].left_breach is True
    assert rows[0].right_breach is False
    assert rows[-1].left_backlog_minutes == 0


def test_portfolio_summary_counts_clearing_and_breaching(store: Store) -> None:
    seed_scenarios(store)
    summary = portfolio_summary(store)
    assert (summary.scenarios, summary.clearing, summary.breaching) == (2, 1, 1)
    assert summary.best_code == "CAP-STAFFED"
    assert summary.median_peak_utilisation_pct is not None


def test_plan_effectiveness_prices_clearance_per_extra_minute(store: Store) -> None:
    tight_id, _staffed_id = seed_scenarios(store)
    create_plan(
        store,
        actor=ACTOR,
        code="PLAN-OT",
        scenario_id=tight_id,
        name="Overtime",
        extra_minutes_per_week=10,
    )
    create_plan(
        store,
        actor=ACTOR,
        code="PLAN-BIG",
        scenario_id=tight_id,
        name="Second lab",
        extra_minutes_per_week=2400,
    )
    rows = plan_effectiveness(store, tight_id)
    assert [row.plan_code for row in rows] == ["PLAN-OT", "PLAN-BIG"]
    assert rows[0].clears is True
    assert rows[0].backlog_cleared_minutes == 10
    assert str(rows[0].cleared_per_extra_minute) == "1.00"


def test_sensitivity_comparison_sweeps_both_scenarios(store: Store) -> None:
    tight_id, staffed_id = seed_scenarios(store)
    rows = sensitivity_comparison(store, tight_id, staffed_id, ["0.5", "1", "2"])
    assert [str(row.multiplier) for row in rows] == ["0.5", "1", "2"]
    assert rows[0].left_breach_weeks == 0
    assert rows[1].winner == "CAP-STAFFED"
    flip = winner_flip_point(store, tight_id, staffed_id)
    assert flip.left_code == "CAP-TIGHT"
    assert flip.verdict


def test_plan_portfolio_names_verdicts(store: Store) -> None:
    seed_scenarios(store)
    rows = plan_portfolio(store)
    assert [row.scenario_code for row in rows] == ["CAP-STAFFED", "CAP-TIGHT"]
    assert all(row.verdict == "no plans saved" for row in rows)


def test_headroom_ranking_orders_thinnest_first(store: Store) -> None:
    seed_scenarios(store)
    rows = headroom_ranking(store)
    assert len(rows) == 2
    assert (rows[0].headroom_pct or 0) <= (rows[1].headroom_pct or 0)


def test_peak_weeks_worst_first(store: Store) -> None:
    seed_scenarios(store)
    rows = peak_weeks(store)
    assert len(rows) == 2
    assert rows[0].peak_backlog_minutes >= rows[1].peak_backlog_minutes


def test_slack_profile_names_idle_bought_capacity(store: Store) -> None:
    seed_scenarios(store)
    rows = slack_profile(store)
    assert [row.scenario_code for row in rows] == ["CAP-STAFFED", "CAP-TIGHT"]
    assert rows[0].idle_pct is not None and rows[0].idle_pct >= 50
    assert rows[0].verdict == "half the bought capacity idle"
    assert rows[0].slack_minutes > 0
    assert rows[1].verdict == "no slack where it matters"


def test_lever_dependence_names_the_load_bearing_lever(store: Store) -> None:
    seed_scenarios(store)
    rows = {row.scenario_code: row for row in lever_dependence(store)}
    assert rows["CAP-TIGHT"].verdict == "breaches even with every lever"
    assert rows["CAP-STAFFED"].extra_minutes_per_week == 2400
    assert rows["CAP-STAFFED"].breaches_without_extra >= 1
    assert rows["CAP-STAFFED"].verdict == "hire is load-bearing"


def test_backlog_ageing_integrates_over_weeks(store: Store) -> None:
    seed_scenarios(store)
    rows = backlog_ageing(store)
    assert [row.scenario_code for row in rows] == ["CAP-TIGHT", "CAP-STAFFED"]
    assert rows[0].backlog_week_minutes == 10
    assert rows[0].weeks_backlogged == 1
    assert rows[0].longest_streak_weeks == 1
    assert rows[0].verdict == "brief queue"
    assert rows[1].verdict == "backlog never forms"


def test_utilisation_stability_ranks_hottest_plan_first(store: Store) -> None:
    seed_scenarios(store)
    rows = utilisation_stability(store)
    assert [row.scenario_code for row in rows] == ["CAP-TIGHT", "CAP-STAFFED"]
    assert rows[0].horizon_weeks == 4
    assert rows[0].median_utilisation_pct is not None
    assert rows[1].median_utilisation_pct is not None
    assert rows[0].median_utilisation_pct > rows[1].median_utilisation_pct
    assert rows[0].weeks_over_ninety >= 1
    assert rows[1].weeks_over_ninety == 0
    assert rows[0].spread_pct is not None and rows[0].spread_pct >= 0
    assert rows[1].verdict in {"runs steady", "uneven but manageable"}
