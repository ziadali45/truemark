"""Capacity stability: backlog age and utilisation spread.

Comparison ranks rival scenarios; stability asks how each
plan feels over its horizon. A backlog that lingers and a
load that lurches both fail the lab in ways a peak figure
hides, so they are measured apart from the head-to-head.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import capacity_sim as sim
from truemark.store import Store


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
        final = weeks[-1].backlog_minutes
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
