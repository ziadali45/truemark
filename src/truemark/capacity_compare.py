"""Capacity scenario comparison: rival plans side by side.

A single scenario answers whether one plan copes. Planning
meetings argue between plans — hire versus overtime, this
quarter's demand view versus last quarter's — and that
argument needs both simulations on the same footing: same
weekly model, each scenario's own levers, deltas signed so
the better plan is visible without mental arithmetic.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import capacity_sim as sim
from truemark.capacity_whatif_plans import evaluate_plan, list_plans, plan_inputs
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import parse_decimal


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


class SensitivityComparison(NamedTuple):
    multiplier: Decimal
    left_breach_weeks: int
    right_breach_weeks: int
    left_final_backlog_minutes: int
    right_final_backlog_minutes: int
    winner: str


def sensitivity_comparison(
    store: Store, left_id: int, right_id: int, multipliers: list[str]
) -> list[SensitivityComparison]:
    """Two scenarios swept over the same demand multipliers.

    A plan that wins at today's demand but loses at a fifth
    more is a fragile plan; the sweep shows where the winner
    flips, which is the number a planner actually needs.
    """
    if left_id == right_id:
        raise ValidationError("compare needs two different scenarios")
    if not multipliers or len(multipliers) > 20:
        raise ValidationError("sensitivity needs between 1 and 20 multipliers")
    left = sim.get_scenario(store, left_id)
    right = sim.get_scenario(store, right_id)
    left_inputs = sim.weekly_inputs(store, left)
    right_inputs = sim.weekly_inputs(store, right)
    rows: list[SensitivityComparison] = []
    for text in multipliers:
        multiplier = _multiplier(text)
        left_weeks = sim.simulate_weeks(left_inputs, multiplier)
        right_weeks = sim.simulate_weeks(right_inputs, multiplier)
        left_breaches = sum(1 for week in left_weeks if week.breach)
        right_breaches = sum(1 for week in right_weeks if week.breach)
        left_backlog = left_weeks[-1].backlog_minutes if left_weeks else 0
        right_backlog = right_weeks[-1].backlog_minutes if right_weeks else 0
        if (left_breaches, left_backlog) < (right_breaches, right_backlog):
            winner = left.code
        elif (right_breaches, right_backlog) < (left_breaches, left_backlog):
            winner = right.code
        else:
            winner = ""
        rows.append(
            SensitivityComparison(
                multiplier=multiplier,
                left_breach_weeks=left_breaches,
                right_breach_weeks=right_breaches,
                left_final_backlog_minutes=left_backlog,
                right_final_backlog_minutes=right_backlog,
                winner=winner,
            )
        )
    return rows


def _multiplier(text: str) -> Decimal:
    multiplier = parse_decimal("multiplier", text)
    if not 0 < multiplier <= 10:
        raise ValidationError(f"multiplier {text!r} must be above 0 and at most 10")
    return multiplier


class FlipPoint(NamedTuple):
    left_code: str
    right_code: str
    flip_multiplier: Decimal | None
    verdict: str


def winner_flip_point(store: Store, left_id: int, right_id: int) -> FlipPoint:
    """First swept multiplier where the comparison winner changes."""
    sweep = [str(Decimal(step) / 10) for step in range(5, 31, 5)]
    rows = sensitivity_comparison(store, left_id, right_id, sweep)
    first_winner = rows[0].winner if rows else ""
    for row in rows[1:]:
        if row.winner and first_winner and row.winner != first_winner:
            return FlipPoint(
                left_code=sim.get_scenario(store, left_id).code,
                right_code=sim.get_scenario(store, right_id).code,
                flip_multiplier=row.multiplier,
                verdict=f"winner flips to {row.winner} at x{row.multiplier} demand",
            )
    return FlipPoint(
        left_code=sim.get_scenario(store, left_id).code,
        right_code=sim.get_scenario(store, right_id).code,
        flip_multiplier=None,
        verdict="winner does not flip between x0.5 and x3 demand",
    )


class PlanPortfolioRow(NamedTuple):
    scenario_code: str
    plans: int
    adopted: int
    cheapest_clearing_plan: str
    cheapest_extra_minutes: int | None
    verdict: str


def plan_portfolio(store: Store) -> list[PlanPortfolioRow]:
    """Saved-plan position per scenario, cheapest clearing named.

    Portfolio summary counts scenarios; this counts the plans
    attached to them, because a scenario with no clearing
    plan is a forecast, while one with a priced clearing
    plan is a decision waiting for a signature.
    """
    rows: list[PlanPortfolioRow] = []
    for scenario in sim.list_scenarios(store):
        plans = plan_effectiveness(store, scenario.id)
        clearing = [plan for plan in plans if plan.clears]
        cheapest = min(clearing, key=lambda plan: plan.extra_minutes_per_week, default=None)
        adopted = sum(1 for plan in plans if plan.status == "adopted")
        if adopted:
            verdict = "plan adopted"
        elif cheapest is not None:
            verdict = "clearing plan priced, not adopted"
        elif plans:
            verdict = "plans saved, none clears"
        else:
            verdict = "no plans saved"
        rows.append(
            PlanPortfolioRow(
                scenario_code=scenario.code,
                plans=len(plans),
                adopted=adopted,
                cheapest_clearing_plan=cheapest.plan_code if cheapest else "",
                cheapest_extra_minutes=(cheapest.extra_minutes_per_week if cheapest else None),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: row.scenario_code)


class HeadroomRow(NamedTuple):
    scenario_code: str
    demand_multiplier: Decimal
    breach_weeks: int
    headroom_pct: float | None
    verdict: str


def headroom_ranking(store: Store) -> list[HeadroomRow]:
    """How much demand growth each scenario absorbs before breach.

    Ranking by today's backlog rewards scenarios already
    drowning slowly. Headroom bisects the multiplier where
    the first breach week appears, so the planner sees the
    margin, not just the current position.
    """
    rows: list[HeadroomRow] = []
    for scenario in sim.list_scenarios(store):
        inputs = sim.weekly_inputs(store, scenario)
        base_weeks = sim.simulate_weeks(inputs, scenario.demand_multiplier)
        base_breaches = sum(1 for week in base_weeks if week.breach)
        if base_breaches:
            rows.append(
                HeadroomRow(
                    scenario_code=scenario.code,
                    demand_multiplier=scenario.demand_multiplier,
                    breach_weeks=base_breaches,
                    headroom_pct=0.0,
                    verdict="already breaching at planned demand",
                )
            )
            continue
        low = float(scenario.demand_multiplier)
        high = low * 4
        for _ in range(24):
            mid = (low + high) / 2
            weeks = sim.simulate_weeks(inputs, Decimal(str(mid)))
            if any(week.breach for week in weeks):
                high = mid
            else:
                low = mid
        base = float(scenario.demand_multiplier)
        headroom = round(100.0 * (low - base) / base, 1) if base else None
        verdict = "absorbs growth" if (headroom or 0) >= 20 else "thin margin"
        rows.append(
            HeadroomRow(
                scenario_code=scenario.code,
                demand_multiplier=scenario.demand_multiplier,
                breach_weeks=0,
                headroom_pct=headroom,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.headroom_pct is None, row.headroom_pct or 0))


class PeakWeek(NamedTuple):
    scenario_code: str
    peak_week_start: date | None
    peak_backlog_minutes: int
    peak_utilisation_pct: Decimal | None
    breach_weeks: int
    recovery_week_start: date | None
    verdict: str


def peak_weeks(store: Store) -> list[PeakWeek]:
    """Worst week and recovery point per scenario.

    Totals hide timing: a backlog that peaks in week three
    and recovers is a rostering problem, while one still
    rising at the horizon is a hiring problem. The recovery
    week is the first week after the peak with no backlog.
    """
    rows: list[PeakWeek] = []
    for scenario in sim.list_scenarios(store):
        weeks = sim.simulate_weeks(sim.weekly_inputs(store, scenario), scenario.demand_multiplier)
        if not weeks:
            rows.append(
                PeakWeek(
                    scenario_code=scenario.code,
                    peak_week_start=None,
                    peak_backlog_minutes=0,
                    peak_utilisation_pct=None,
                    breach_weeks=0,
                    recovery_week_start=None,
                    verdict="no simulated weeks",
                )
            )
            continue
        peak = max(weeks, key=lambda week: week.backlog_minutes)
        peak_index = weeks.index(peak)
        recovery = next(
            (week.week_start for week in weeks[peak_index:] if week.backlog_minutes == 0),
            None,
        )
        breaches = sum(1 for week in weeks if week.breach)
        if peak.backlog_minutes == 0:
            verdict = "never backlogged"
        elif recovery is None:
            verdict = "no recovery inside horizon"
        elif peak_index == len(weeks) - 1:
            verdict = "peak at horizon end"
        else:
            verdict = "peaks then recovers"
        rows.append(
            PeakWeek(
                scenario_code=scenario.code,
                peak_week_start=peak.week_start,
                peak_backlog_minutes=peak.backlog_minutes,
                peak_utilisation_pct=peak.utilisation_pct,
                breach_weeks=breaches,
                recovery_week_start=recovery,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: -row.peak_backlog_minutes)


class SlackRow(NamedTuple):
    scenario_code: str
    slack_minutes: int
    slack_weeks: int
    tightest_utilisation_pct: Decimal | None
    idle_pct: float | None
    verdict: str


def slack_profile(store: Store) -> list[SlackRow]:
    """Unused capacity per scenario, most idle first.

    Breach reports punish too little capacity; slack reports
    punish too much. A scenario buying a second technician
    to clear ten minutes a week shows up here as idle time
    the lab pays for every week of the horizon, which is
    the other half of the staffing decision.
    """
    rows: list[SlackRow] = []
    for scenario in sim.list_scenarios(store):
        weeks = sim.simulate_weeks(sim.weekly_inputs(store, scenario), scenario.demand_multiplier)
        # Backlog carried into a week consumes its capacity first;
        # demand alone understates how busy a recovery week is.
        busy_slack = 0
        carried = 0
        for week in weeks:
            due = carried + week.demand_minutes
            busy_slack += max(0, week.available_minutes - due)
            carried = week.backlog_minutes
        available = sum(week.available_minutes for week in weeks)
        idle_pct = round(100.0 * busy_slack / available, 1) if available else None
        utils = [week.utilisation_pct for week in weeks if week.utilisation_pct is not None]
        if any(week.breach for week in weeks):
            verdict = "no slack where it matters"
        elif idle_pct is not None and idle_pct >= 50:
            verdict = "half the bought capacity idle"
        elif idle_pct is not None and idle_pct >= 25:
            verdict = "comfortable but paid for"
        else:
            verdict = "capacity well used"
        rows.append(
            SlackRow(
                scenario_code=scenario.code,
                slack_minutes=busy_slack,
                slack_weeks=sum(1 for week in weeks if not week.breach),
                tightest_utilisation_pct=max(utils) if utils else None,
                idle_pct=idle_pct,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-(row.idle_pct or 0), row.scenario_code))


class LeverDependence(NamedTuple):
    scenario_code: str
    breach_weeks: int
    breaches_without_extra: int
    breaches_without_overtime: int
    extra_minutes_per_week: int
    overtime_pct: Decimal
    verdict: str


def lever_dependence(store: Store) -> list[LeverDependence]:
    """Which lever each scenario actually depends on.

    A scenario can clear because of a hire, because of
    overtime, or because the roster was enough all along.
    Removing one lever at a time from the same weekly
    inputs names the load-bearing assumption, so a plan
    sold as a hire is not quietly an overtime plan.
    """
    rows: list[LeverDependence] = []
    for scenario in sim.list_scenarios(store):
        inputs = sim.weekly_inputs(store, scenario)
        extra = scenario.extra_technicians * scenario.extra_minutes_per_week
        base = sim.simulate_weeks(inputs, scenario.demand_multiplier)
        without_extra = sim.simulate_weeks(
            [(monday, demand, max(0, available - extra)) for monday, demand, available in inputs],
            scenario.demand_multiplier,
        )
        factor = Decimal(1) + scenario.overtime_pct / Decimal(100)
        without_overtime = sim.simulate_weeks(
            [
                (
                    monday,
                    demand,
                    int((Decimal(available - extra) / factor).to_integral_value()) + extra
                    if factor
                    else available,
                )
                for monday, demand, available in inputs
            ],
            scenario.demand_multiplier,
        )
        breaches = sum(1 for week in base if week.breach)
        no_extra = sum(1 for week in without_extra if week.breach)
        no_overtime = sum(1 for week in without_overtime if week.breach)
        if breaches:
            verdict = "breaches even with every lever"
        elif no_extra > breaches and no_overtime > breaches:
            verdict = "needs both levers"
        elif no_extra > breaches:
            verdict = "hire is load-bearing"
        elif no_overtime > breaches:
            verdict = "overtime is load-bearing"
        else:
            verdict = "roster alone copes"
        rows.append(
            LeverDependence(
                scenario_code=scenario.code,
                breach_weeks=breaches,
                breaches_without_extra=no_extra,
                breaches_without_overtime=no_overtime,
                extra_minutes_per_week=extra,
                overtime_pct=scenario.overtime_pct,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.verdict, row.scenario_code))


class BacklogAgeing(NamedTuple):
    scenario_code: str
    backlog_week_minutes: int
    weeks_backlogged: int
    longest_streak_weeks: int
    final_backlog_minutes: int
    verdict: str


def backlog_ageing(store: Store) -> list[BacklogAgeing]:
    """How long backlog lives, not just how big it gets.

    Peak backlog rewards a sharp spike that clears; ageing
    integrates backlog over weeks, so a small backlog that
    never clears outranks a large one that recovers. The
    longest streak names whether customers wait in one
    long queue or several short ones.
    """
    rows: list[BacklogAgeing] = []
    for scenario in sim.list_scenarios(store):
        weeks = sim.simulate_weeks(sim.weekly_inputs(store, scenario), scenario.demand_multiplier)
        streak = 0
        longest = 0
        for week in weeks:
            streak = streak + 1 if week.backlog_minutes > 0 else 0
            longest = max(longest, streak)
        integral = sum(week.backlog_minutes for week in weeks)
        final = weeks[-1].backlog_minutes if weeks else 0
        if integral == 0:
            verdict = "backlog never forms"
        elif final > 0 and longest >= 4:
            verdict = "backlog settles in"
        elif final > 0:
            verdict = "still queued at horizon"
        elif longest >= 4:
            verdict = "long queue, eventually clears"
        else:
            verdict = "brief queue"
        rows.append(
            BacklogAgeing(
                scenario_code=scenario.code,
                backlog_week_minutes=integral,
                weeks_backlogged=sum(1 for week in weeks if week.backlog_minutes > 0),
                longest_streak_weeks=longest,
                final_backlog_minutes=final,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.backlog_week_minutes, row.scenario_code))


class UtilisationStability(NamedTuple):
    scenario_code: str
    median_utilisation_pct: Decimal | None
    spread_pct: Decimal | None
    weeks_over_ninety: int
    horizon_weeks: int
    verdict: str


def utilisation_stability(store: Store) -> list[UtilisationStability]:
    """Whether a plan runs steady or lurches week to week.

    Two scenarios can share a peak and a backlog integral
    while one runs flat and the other alternates idle and
    overloaded weeks; the spread between the quietest and
    busiest week separates them, and the count of weeks
    over ninety percent says how often there is no room
    left for a rush job. Weeks with no rostered capacity
    carry no utilisation and are left out of both.
    """
    rows: list[UtilisationStability] = []
    for scenario in sim.list_scenarios(store):
        weeks = sim.simulate_weeks(sim.weekly_inputs(store, scenario), scenario.demand_multiplier)
        loads = sorted(week.utilisation_pct for week in weeks if week.utilisation_pct is not None)
        if not loads:
            rows.append(
                UtilisationStability(
                    scenario_code=scenario.code,
                    median_utilisation_pct=None,
                    spread_pct=None,
                    weeks_over_ninety=0,
                    horizon_weeks=len(weeks),
                    verdict="no rostered capacity to judge",
                )
            )
            continue
        middle = len(loads) // 2
        median = loads[middle] if len(loads) % 2 else (loads[middle - 1] + loads[middle]) / 2
        spread = loads[-1] - loads[0]
        hot = sum(1 for load in loads if load > 90)
        if hot == len(loads):
            verdict = "every week runs hot"
        elif spread >= 60:
            verdict = "lurches between idle and overloaded"
        elif median > 90:
            verdict = "steady but no room for rush work"
        elif spread <= 20:
            verdict = "runs steady"
        else:
            verdict = "uneven but manageable"
        row = UtilisationStability(
            scenario.code,
            median.quantize(Decimal("0.1")),
            spread.quantize(Decimal("0.1")),
            hot,
            len(weeks),
            verdict,
        )
        rows.append(row)
    return sorted(
        rows,
        key=lambda row: (
            row.median_utilisation_pct is None,
            -(row.median_utilisation_pct or Decimal(0)),
            row.scenario_code,
        ),
    )
