"""Scenario comparison: winner on coping, ranking best first."""

import pytest

from helpers import ACTOR, make_job
from truemark.capacity import set_weekly_capacity
from truemark.capacity_compare import compare_scenarios, scenario_ranking
from truemark.capacity_sim import create_scenario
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
