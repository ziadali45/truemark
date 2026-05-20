"""Capacity what-if analysis over a saved scenario.

The simulation answers "what happens at these levers"; this
layer answers the inverse questions: how far demand can grow
before a week breaches, and what extra minutes clear it.
Every answer re-simulates the scenario's own weekly inputs.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark.capacity_sim import (
    CapacityScenario,
    get_scenario,
    simulate_weeks,
    summarise_weeks,
    weekly_inputs,
)
from truemark.errors import ValidationError
from truemark.store import Store

Inputs = list[tuple[date, int, int]]


class Breakeven(NamedTuple):
    scenario_id: int
    scenario_code: str
    breakeven_multiplier: Decimal | None
    capped: bool
    base_breach_weeks: int
    base_final_backlog_minutes: int


class RequiredMinutes(NamedTuple):
    scenario_id: int
    extra_minutes_per_week: int
    extra_fte: Decimal
    already_clear: bool
    unreachable: bool


def _breaches(inputs: Inputs, multiplier: Decimal, extra_per_week: int = 0) -> int:
    adjusted = [(day, demand, avail + extra_per_week) for day, demand, avail in inputs]
    return sum(1 for week in simulate_weeks(adjusted, multiplier) if week.breach)


def _summary(
    scenario: CapacityScenario, inputs: Inputs, multiplier: Decimal, extra: int = 0
) -> tuple[int, int, int, int, Decimal, Decimal]:
    adjusted = [(day, demand, avail + extra) for day, demand, avail in inputs]
    return summarise_weeks(scenario, simulate_weeks(adjusted, multiplier))


def breakeven_multiplier(store: Store, scenario_id: int) -> Breakeven:
    """Highest demand multiplier (0.01 steps) with no breach week.

    Binary search over the deterministic simulation: breach
    count is monotone in the multiplier, so the boundary is
    exact at the stated precision, not sampled.
    """
    scenario = get_scenario(store, scenario_id)
    inputs = weekly_inputs(store, scenario)
    base = _summary(scenario, inputs, scenario.demand_multiplier)
    if _breaches(inputs, Decimal("10")) == 0:
        return Breakeven(scenario.id, scenario.code, Decimal("10"), True, base[3], base[2])
    if _breaches(inputs, Decimal("0.01")) > 0:
        return Breakeven(scenario.id, scenario.code, None, False, base[3], base[2])
    low, high = 1, 1000  # hundredths: low clears, high breaches
    while high - low > 1:
        middle = (low + high) // 2
        if _breaches(inputs, Decimal(middle) / 100) == 0:
            low = middle
        else:
            high = middle
    return Breakeven(scenario.id, scenario.code, Decimal(low) / 100, False, base[3], base[2])


def required_extra_minutes(
    store: Store, scenario_id: int, *, max_extra: int = 100800
) -> RequiredMinutes:
    """Smallest uniform extra minutes/week that clears every breach."""
    if isinstance(max_extra, bool) or not 0 <= max_extra <= 100800:
        raise ValidationError("max_extra must be between 0 and 100800")
    scenario = get_scenario(store, scenario_id)
    inputs = weekly_inputs(store, scenario)
    multiplier = scenario.demand_multiplier
    if _breaches(inputs, multiplier) == 0:
        return RequiredMinutes(scenario.id, 0, Decimal("0"), True, False)
    if _breaches(inputs, multiplier, max_extra) > 0:
        fte = (Decimal(max_extra) / 2400).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return RequiredMinutes(scenario.id, max_extra, fte, False, True)
    low, high = 0, max_extra  # low breaches, high clears
    while high - low > 1:
        middle = (low + high) // 2
        if _breaches(inputs, multiplier, middle) == 0:
            high = middle
        else:
            low = middle
    fte = (Decimal(high) / 2400).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return RequiredMinutes(scenario.id, high, fte, False, False)
