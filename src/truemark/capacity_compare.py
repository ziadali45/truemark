"""Capacity scenario comparison: rival plans side by side.

A single scenario answers whether one plan copes. Planning
meetings argue between plans — hire versus overtime, this
quarter's demand view versus last quarter's — and that
argument needs both simulations on the same footing: same
weekly model, each scenario's own levers, deltas signed so
the better plan is visible without mental arithmetic.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark import capacity_sim as sim
from truemark.errors import ValidationError
from truemark.store import Store


class ScenarioFigures(NamedTuple):
    scenario_id: int
    code: str
    clears: bool
    horizon_weeks: int
    demand_multiplier: Decimal
    breach_weeks: int
    final_backlog_minutes: int
    total_demand_minutes: int
    total_available_minutes: int
    required_extra_fte: Decimal
    peak_utilisation_pct: Decimal


def scenario_figures(store: Store, scenario: sim.CapacityScenario) -> ScenarioFigures:
    """One scenario simulated at its own levers, headline figures."""
    weeks = sim.simulate_weeks(sim.weekly_inputs(store, scenario), scenario.demand_multiplier)
    demand, available, backlog, breaches, peak, fte = sim.summarise_weeks(scenario, weeks)
    return ScenarioFigures(
        scenario_id=scenario.id,
        code=scenario.code,
        horizon_weeks=scenario.horizon_weeks,
        demand_multiplier=scenario.demand_multiplier,
        total_demand_minutes=demand,
        total_available_minutes=available,
        final_backlog_minutes=backlog,
        breach_weeks=breaches,
        peak_utilisation_pct=peak,
        required_extra_fte=fte,
        clears=breaches == 0,
    )


class ScenarioComparison(NamedTuple):
    left_code: str
    right_code: str
    winner: str
    verdict: str
    backlog_delta_minutes: int
    breach_weeks_delta: int
    demand_delta_minutes: int
    available_delta_minutes: int
    required_fte_delta: Decimal
    peak_utilisation_delta_pct: Decimal


def compare_scenarios(store: Store, left_id: int, right_id: int) -> ScenarioComparison:
    """Right minus left, with the winner named on coping, not size.

    A plan that clears every week beats one that does not,
    whatever its demand assumption; between two clearing or
    two breaching plans the smaller final backlog wins, then
    fewer breach weeks. Identical outcomes say so plainly.
    """
    if left_id == right_id:
        raise ValidationError("compare needs two different scenarios")
    left = scenario_figures(store, sim.get_scenario(store, left_id))
    right = scenario_figures(store, sim.get_scenario(store, right_id))
    if left.clears != right.clears:
        winner = left.code if left.clears else right.code
        verdict = f"{winner} clears every week; the other breaches"
    elif left.final_backlog_minutes != right.final_backlog_minutes:
        winner = (
            left.code if left.final_backlog_minutes < right.final_backlog_minutes else right.code
        )
        verdict = f"{winner} ends with less backlog"
    elif left.breach_weeks != right.breach_weeks:
        winner = left.code if left.breach_weeks < right.breach_weeks else right.code
        verdict = f"equal final backlog; {winner} breaches in fewer weeks"
    else:
        winner = ""
        verdict = "scenarios finish identically on backlog and breach weeks"
    return ScenarioComparison(
        left_code=left.code,
        right_code=right.code,
        demand_delta_minutes=right.total_demand_minutes - left.total_demand_minutes,
        available_delta_minutes=right.total_available_minutes - left.total_available_minutes,
        backlog_delta_minutes=right.final_backlog_minutes - left.final_backlog_minutes,
        breach_weeks_delta=right.breach_weeks - left.breach_weeks,
        peak_utilisation_delta_pct=right.peak_utilisation_pct - left.peak_utilisation_pct,
        required_fte_delta=right.required_extra_fte - left.required_extra_fte,
        winner=winner,
        verdict=verdict,
    )


def scenario_ranking(store: Store, *, limit: int = 50) -> list[ScenarioFigures]:
    """Every saved scenario simulated and ranked, best coping first.

    Clearing plans rank above breaching ones; within a class,
    smaller final backlog, then fewer breach weeks, then the
    lower peak utilisation a roster would have to survive.
    """
    if isinstance(limit, bool) or not 1 <= limit <= 200:
        raise ValidationError("limit must be between 1 and 200")
    figures = [scenario_figures(store, scenario) for scenario in sim.list_scenarios(store)]
    figures.sort(
        key=lambda row: (
            not row.clears,
            row.final_backlog_minutes,
            row.breach_weeks,
            row.peak_utilisation_pct,
            row.code,
        )
    )
    return figures[:limit]
