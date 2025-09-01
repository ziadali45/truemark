"""Deterministic lab capacity simulation over weekly buckets.

A scenario fixes the levers a planner can pull: horizon, demand
multiplier, extra technicians at a stated weekly minute rate, and
overtime as a percentage of rostered minutes. Demand comes either
from a saved demand forecast (monthly expected minutes prorated
into each week by its share of the month) or from the open-job
queue landing in week one. Availability is roster-derived:
weekly capacity prorated over business days that are neither lab
holidays nor approved leave. Unserved demand carries into the
next week as backlog; there is no randomness anywhere, so the
same scenario over the same data always reproduces its run.
"""

from datetime import date as _date
from datetime import timedelta
from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.dates import parse_date
from truemark.demand_forecast import get_forecast
from truemark.errors import ValidationError
from truemark.store import Store

DEMAND_SOURCES = ("forecast", "open_jobs")
_SCENARIO = (
    "id, code, starts_on, horizon_weeks, demand_multiplier, extra_technicians,"
    " extra_minutes_per_week, overtime_pct, demand_source, forecast_id, created_by, note"
)
_RUN = (
    "id, scenario_id, run_on, run_by, demand_multiplier, total_demand_minutes,"
    " total_available_minutes, final_backlog_minutes, breach_weeks,"
    " peak_utilisation_pct, required_extra_fte"
)
_WEEK = (
    "id, run_id, week_start, demand_minutes, available_minutes, backlog_minutes,"
    " utilisation_pct, breach"
)


class CapacityScenario(NamedTuple):
    id: int
    code: str
    starts_on: _date
    horizon_weeks: int
    demand_multiplier: Decimal
    extra_technicians: int
    extra_minutes_per_week: int
    overtime_pct: Decimal
    demand_source: str
    forecast_id: int | None
    created_by: str
    note: str


class CapacityRun(NamedTuple):
    id: int
    scenario_id: int
    run_on: _date
    run_by: str
    demand_multiplier: Decimal
    total_demand_minutes: int
    total_available_minutes: int
    final_backlog_minutes: int
    breach_weeks: int
    peak_utilisation_pct: Decimal
    required_extra_fte: Decimal


class CapacityRunWeek(NamedTuple):
    id: int
    run_id: int
    week_start: _date
    demand_minutes: int
    available_minutes: int
    backlog_minutes: int
    utilisation_pct: Decimal | None
    breach: bool


def create_scenario(
    store: Store,
    *,
    actor: str,
    code: str,
    starts_on: str,
    horizon_weeks: int = 12,
    demand_multiplier: str = "1",
    extra_technicians: int = 0,
    extra_minutes_per_week: int = 0,
    overtime_pct: str = "0",
    demand_source: str = "open_jobs",
    forecast_id: int | None = None,
    note: str | None = None,
) -> CapacityScenario:
    """Save a scenario; starts_on snaps back to its week's Monday."""
    cleaned = validation.require_code("code", code)
    monday = parse_date("starts_on", starts_on)
    monday -= timedelta(days=monday.weekday())
    if not 1 <= horizon_weeks <= 52:
        raise ValidationError("horizon_weeks must be between 1 and 52")
    multiplier = validation.parse_decimal("demand_multiplier", demand_multiplier)
    if not 0 < multiplier <= 10:
        raise ValidationError("demand_multiplier must be above 0 and at most 10")
    overtime = validation.parse_decimal("overtime_pct", overtime_pct)
    if not 0 <= overtime <= 100:
        raise ValidationError("overtime_pct must be between 0 and 100")
    if extra_technicians < 0 or extra_minutes_per_week < 0:
        raise ValidationError("extra technicians and minutes must not be negative")
    if extra_technicians and not extra_minutes_per_week:
        raise ValidationError("extra_technicians requires extra_minutes_per_week per technician")
    source = validation.require_choice("demand_source", demand_source, DEMAND_SOURCES)
    if source == "forecast" and forecast_id is None:
        raise ValidationError("forecast demand_source requires forecast_id")
    if source == "open_jobs" and forecast_id is not None:
        raise ValidationError("open_jobs demand_source takes no forecast_id")
    fields: dict[str, object] = {"starts_on": monday.isoformat(), "horizon_weeks": horizon_weeks}
    fields["demand_multiplier"] = validation.decimal_text(multiplier)
    fields["extra_technicians"] = extra_technicians
    fields["extra_minutes_per_week"] = extra_minutes_per_week
    fields["overtime_pct"] = validation.decimal_text(overtime)
    fields.update(demand_source=source, forecast_id=forecast_id, created_by=actor)
    fields["note"] = validation.optional_text("note", note)
    with store.mutation(actor) as actor:
        if forecast_id is not None:
            get_forecast(store, forecast_id)
        head = (store, actor, "capacity_scenarios", "capacity scenario", "capacity_scenario")
        scenario_id = records.create_coded(*head, cleaned, fields)
    return get_scenario(store, scenario_id)


def get_scenario(store: Store, scenario_id: int) -> CapacityScenario:
    return records.get_record(
        store, CapacityScenario, "capacity_scenarios", _SCENARIO, scenario_id, "capacity scenario"
    )


def list_scenarios(
    store: Store, *, limit: int | None = None, offset: int = 0
) -> list[CapacityScenario]:
    return records.list_filtered(
        store, CapacityScenario, "capacity_scenarios", _SCENARIO, [], "code", (limit, offset)
    )
