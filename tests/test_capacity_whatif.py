"""Inverse capacity questions: breakeven, required minutes, demand cut."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_job
from truemark.capacity import set_weekly_capacity
from truemark.capacity_sim import create_scenario
from truemark.capacity_whatif import breakeven_multiplier, required_extra_minutes
from truemark.errors import ValidationError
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

