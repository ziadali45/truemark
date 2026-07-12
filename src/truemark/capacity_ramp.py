"""Staffing ramps: extra capacity that arrives gradually.

A new technician is not a step change. They start on a
date, work supervised at a fraction of full output, and
reach full minutes after a ramp of some weeks. A plan that
assumes full capacity from week one clears breaches on
paper that the ramp does not clear in the laboratory, so
the ramp is simulated week by week: extra minutes grow
linearly from the start week to the full amount, and the
backlog carries forward exactly as the base simulation
carries it. `earliest_start` answers the hiring question
directly — the last start week that still clears every
breach, or that no start inside the horizon does.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark import capacity_sim as sim
from truemark.errors import ValidationError
from truemark.store import Store


class RampOutcome(NamedTuple):
    scenario_id: int
    start_week: int
    ramp_weeks: int
    full_extra_minutes: int
    total_extra_minutes: int
    breach_weeks: int
    final_backlog_minutes: int
    peak_backlog_minutes: int
    clears: bool


class RampWeek(NamedTuple):
    week: int
    extra_minutes: int
    available_minutes: int
    backlog_minutes: int
    breach: bool


def _validated(start_week: int, ramp_weeks: int, full_extra_minutes: int, horizon: int) -> None:
    if isinstance(start_week, bool) or not 1 <= start_week <= horizon:
        raise ValidationError(f"start_week must be between 1 and {horizon}")
    if isinstance(ramp_weeks, bool) or not 1 <= ramp_weeks <= 52:
        raise ValidationError("ramp_weeks must be between 1 and 52")
    if isinstance(full_extra_minutes, bool) or not 1 <= full_extra_minutes <= 100800:
        raise ValidationError("full_extra_minutes must be between 1 and 100800")


def _extra_for_week(week: int, start_week: int, ramp_weeks: int, full: int) -> int:
    if week < start_week:
        return 0
    fraction = Decimal(min(week - start_week + 1, ramp_weeks)) / Decimal(ramp_weeks)
    return int((Decimal(full) * fraction).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def ramp_weeks_detail(
    store: Store,
    scenario_id: int,
    *,
    start_week: int,
    ramp_weeks: int,
    full_extra_minutes: int,
) -> list[RampWeek]:
    """Week-by-week extra minutes, availability and backlog."""
    scenario = sim.get_scenario(store, scenario_id)
    _validated(start_week, ramp_weeks, full_extra_minutes, scenario.horizon_weeks)
    inputs = sim.weekly_inputs(store, scenario)
    adjusted: list[tuple[date, int, int]] = []
    extras: list[int] = []
    for index, (monday, demand, available) in enumerate(inputs, start=1):
        extra = _extra_for_week(index, start_week, ramp_weeks, full_extra_minutes)
        extras.append(extra)
        adjusted.append((monday, demand, available + extra))
    weeks = sim.simulate_weeks(adjusted, scenario.demand_multiplier)
    return [
        RampWeek(
            index, extras[index - 1], week.available_minutes, week.backlog_minutes, week.breach
        )
        for index, week in enumerate(weeks, start=1)
    ]


def ramp_outcome(
    store: Store,
    scenario_id: int,
    *,
    start_week: int,
    ramp_weeks: int,
    full_extra_minutes: int,
) -> RampOutcome:
    """Whether one staffing ramp clears every breach week."""
    detail = ramp_weeks_detail(
        store,
        scenario_id,
        start_week=start_week,
        ramp_weeks=ramp_weeks,
        full_extra_minutes=full_extra_minutes,
    )
    breaches = sum(1 for week in detail if week.breach)
    return RampOutcome(
        scenario_id=scenario_id,
        start_week=start_week,
        ramp_weeks=ramp_weeks,
        full_extra_minutes=full_extra_minutes,
        total_extra_minutes=sum(week.extra_minutes for week in detail),
        breach_weeks=breaches,
        final_backlog_minutes=detail[-1].backlog_minutes if detail else 0,
        peak_backlog_minutes=max((week.backlog_minutes for week in detail), default=0),
        clears=breaches == 0,
    )


def latest_start(
    store: Store, scenario_id: int, *, ramp_weeks: int, full_extra_minutes: int
) -> RampOutcome | None:
    """The last start week whose ramp still clears, if any does."""
    scenario = sim.get_scenario(store, scenario_id)
    _validated(1, ramp_weeks, full_extra_minutes, scenario.horizon_weeks)
    best: RampOutcome | None = None
    for start in range(1, scenario.horizon_weeks + 1):
        outcome = ramp_outcome(
            store,
            scenario_id,
            start_week=start,
            ramp_weeks=ramp_weeks,
            full_extra_minutes=full_extra_minutes,
        )
        if outcome.clears:
            best = outcome
    return best


class LatestStart(NamedTuple):
    clears: bool
    latest_start_week: int | None
    scenario_id: int


def latest_start_summary(
    store: Store, scenario_id: int, *, ramp_weeks: int, full_extra_minutes: int
) -> LatestStart:
    """Latest clearing ramp start, or that none inside the horizon clears."""
    outcome = latest_start(
        store,
        scenario_id,
        ramp_weeks=ramp_weeks,
        full_extra_minutes=full_extra_minutes,
    )
    week = outcome.start_week if outcome else None
    return LatestStart(outcome is not None, week, scenario_id)
