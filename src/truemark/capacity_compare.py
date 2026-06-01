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
from truemark.capacity_whatif_plans import evaluate_plan, list_plans, plan_inputs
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


class WeekComparison(NamedTuple):
    week_start: str
    left_backlog_minutes: int
    right_backlog_minutes: int
    backlog_delta_minutes: int
    left_breach: bool
    right_breach: bool


def week_by_week(store: Store, left_id: int, right_id: int) -> list[WeekComparison]:
    """Backlog paths aligned by week, shorter horizon padded flat.

    Two plans can end at the same backlog by very different
    roads — one breaching early and recovering, one drifting
    late — and the week rows are where that difference lives.
    Weeks past a scenario's horizon carry its final backlog.
    """
    if left_id == right_id:
        raise ValidationError("compare needs two different scenarios")
    left = sim.get_scenario(store, left_id)
    right = sim.get_scenario(store, right_id)
    left_weeks = sim.simulate_weeks(sim.weekly_inputs(store, left), left.demand_multiplier)
    right_weeks = sim.simulate_weeks(sim.weekly_inputs(store, right), right.demand_multiplier)
    rows: list[WeekComparison] = []
    for index in range(max(len(left_weeks), len(right_weeks))):
        left_week = left_weeks[min(index, len(left_weeks) - 1)] if left_weeks else None
        right_week = right_weeks[min(index, len(right_weeks) - 1)] if right_weeks else None
        anchor = left_week or right_week
        if anchor is None:
            continue
        left_backlog = left_week.backlog_minutes if left_week else 0
        right_backlog = right_week.backlog_minutes if right_week else 0
        rows.append(
            WeekComparison(
                week_start=anchor.week_start.isoformat(),
                left_backlog_minutes=left_backlog,
                right_backlog_minutes=right_backlog,
                backlog_delta_minutes=right_backlog - left_backlog,
                left_breach=bool(left_week and left_week.breach and index < len(left_weeks)),
                right_breach=bool(right_week and right_week.breach and index < len(right_weeks)),
            )
        )
    return rows


class PortfolioSummary(NamedTuple):
    scenarios: int
    clearing: int
    breaching: int
    worst_final_backlog_minutes: int
    best_code: str
    median_peak_utilisation_pct: Decimal | None


def portfolio_summary(store: Store) -> PortfolioSummary:
    """Headline over every saved scenario, for the planning review."""
    ranking = scenario_ranking(store, limit=200)
    peaks = sorted(row.peak_utilisation_pct for row in ranking)
    median_peak = None
    if peaks:
        middle = len(peaks) // 2
        median_peak = peaks[middle] if len(peaks) % 2 else (peaks[middle - 1] + peaks[middle]) / 2
    return PortfolioSummary(
        scenarios=len(ranking),
        clearing=sum(1 for row in ranking if row.clears),
        breaching=sum(1 for row in ranking if not row.clears),
        worst_final_backlog_minutes=max((row.final_backlog_minutes for row in ranking), default=0),
        best_code=ranking[0].code if ranking else "",
        median_peak_utilisation_pct=median_peak,
    )


class PlanEffectiveness(NamedTuple):
    plan_code: str
    status: str
    extra_minutes_per_week: int
    backlog_cleared_minutes: int
    cleared_per_extra_minute: Decimal | None
    breach_weeks: int
    clears: bool
    verdict: str


def plan_effectiveness(store: Store, scenario_id: int) -> list[PlanEffectiveness]:
    """Saved plans ranked by backlog cleared per extra minute.

    A plan that clears by buying a second laboratory is not
    the same decision as one that clears with an hour of
    overtime; effectiveness prices the clearance so the
    cheaper sufficient plan wins the argument.
    """
    scenario = sim.get_scenario(store, scenario_id)
    inputs = sim.weekly_inputs(store, scenario)
    base_weeks = sim.simulate_weeks(inputs, scenario.demand_multiplier)
    base_backlog_weeks = sum(week.backlog_minutes for week in base_weeks)
    rows: list[PlanEffectiveness] = []
    for plan in list_plans(store, scenario_id=scenario_id):
        if plan.status == "discarded":
            continue
        evaluation = evaluate_plan(store, plan.id)
        adjusted = plan_inputs(plan, inputs)
        multiplier = plan.demand_multiplier or scenario.demand_multiplier
        plan_weeks = sim.simulate_weeks(adjusted, multiplier)
        plan_backlog_weeks = sum(week.backlog_minutes for week in plan_weeks)
        cleared = max(0, base_backlog_weeks - plan_backlog_weeks)
        per_minute = None
        if plan.extra_minutes_per_week > 0:
            per_minute = (Decimal(cleared) / Decimal(plan.extra_minutes_per_week)).quantize(
                Decimal("0.01")
            )
        if evaluation.clears and plan.extra_minutes_per_week == 0:
            verdict = "clears with no extra minutes"
        elif evaluation.clears:
            verdict = "clears; priced by cleared backlog per extra minute"
        elif cleared:
            verdict = "helps but still breaches"
        else:
            verdict = "no backlog cleared"
        rows.append(
            PlanEffectiveness(
                plan_code=plan.code,
                status=plan.status,
                extra_minutes_per_week=plan.extra_minutes_per_week,
                backlog_cleared_minutes=cleared,
                cleared_per_extra_minute=per_minute,
                breach_weeks=evaluation.breach_weeks,
                clears=evaluation.clears,
                verdict=verdict,
            )
        )
    return sorted(
        rows,
        key=lambda row: (
            not row.clears,
            -(row.cleared_per_extra_minute or Decimal(0)),
            row.extra_minutes_per_week,
            row.plan_code,
        ),
    )
