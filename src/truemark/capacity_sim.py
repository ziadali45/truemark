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

import calendar
from datetime import date as _date
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.capacity import OPEN_STATUSES
from truemark.dates import parse_date
from truemark.demand_forecast import get_forecast
from truemark.errors import ValidationError
from truemark.roster_availability import available_minutes
from truemark.store import Store
from truemark.technicians import list_technicians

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


class WeekFigures(NamedTuple):
    """One simulated week's demand, capacity and backlog figures."""

    week_start: _date
    demand_minutes: int
    available_minutes: int
    backlog_minutes: int
    utilisation_pct: Decimal | None
    breach: bool


class CapacityRunWeek(WeekFigures):
    """A simulated week as stored against a saved run."""

    id: int
    run_id: int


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


class SimulatedWeek(WeekFigures):
    """A simulated week before it is stored against a run."""


def _round_minutes(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _forecast_weekly_demand(store: Store, scenario: CapacityScenario) -> list[int]:
    rows = store.query_all(
        "SELECT period, SUM(expected_minutes) AS minutes FROM demand_forecast_lines"
        " WHERE forecast_id = ? GROUP BY period",
        (scenario.forecast_id,),
    )
    monthly = {str(row["period"]): int(row["minutes"]) for row in rows}
    demand: list[int] = []
    for offset in range(scenario.horizon_weeks):
        monday = scenario.starts_on + timedelta(weeks=offset)
        period = f"{monday.year:04d}-{monday.month:02d}"
        days_in_month = calendar.monthrange(monday.year, monday.month)[1]
        share = Decimal(monthly.get(period, 0)) * 7 / Decimal(days_in_month)
        demand.append(_round_minutes(share))
    return demand


def _open_job_minutes(store: Store) -> int:
    placeholders = ", ".join("?" for _ in OPEN_STATUSES)
    rows = store.query_all(
        "SELECT p.estimated_minutes AS proc_minutes,"
        " (SELECT COUNT(*) FROM measurement_points mp WHERE mp.job_id = j.id) AS points"
        f" FROM calibration_jobs j LEFT JOIN procedures p ON p.id = j.procedure_id"
        f" WHERE j.status IN ({placeholders})",
        OPEN_STATUSES,
    )
    total = 0
    for row in rows:
        proc = row["proc_minutes"]
        total += int(proc) if proc is not None else max(30, 15 * int(row["points"]))
    return total


def _weekly_inputs(store: Store, scenario: CapacityScenario) -> list[tuple[_date, int, int]]:
    """(week_start, base demand, available) before the multiplier."""
    if scenario.demand_source == "forecast":
        demand = _forecast_weekly_demand(store, scenario)
    else:
        demand = [_open_job_minutes(store)] + [0] * (scenario.horizon_weeks - 1)
    technicians = list_technicians(store, active_only=True)
    inputs: list[tuple[_date, int, int]] = []
    for offset in range(scenario.horizon_weeks):
        monday = scenario.starts_on + timedelta(weeks=offset)
        rostered = sum(
            available_minutes(store, tech.id, starts_on=monday, ends_on=monday + timedelta(days=6))
            for tech in technicians
        )
        overtime = _round_minutes(Decimal(rostered) * scenario.overtime_pct / Decimal(100))
        extra = scenario.extra_technicians * scenario.extra_minutes_per_week
        inputs.append((monday, demand[offset], rostered + overtime + extra))
    return inputs


def simulate_weeks(
    inputs: list[tuple[_date, int, int]], multiplier: Decimal
) -> list[SimulatedWeek]:
    """Carry unserved demand forward; breach when backlog remains."""
    backlog, weeks = 0, []
    for monday, base_demand, available in inputs:
        demand = _round_minutes(Decimal(base_demand) * multiplier)
        due = backlog + demand
        backlog = max(0, due - available)
        utilisation = None
        if available:
            raw = Decimal(due) * 100 / Decimal(available)
            utilisation = raw.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        weeks.append(SimulatedWeek(monday, demand, available, backlog, utilisation, backlog > 0))
    return weeks


def _summarise(
    scenario: CapacityScenario, weeks: list[SimulatedWeek]
) -> tuple[int, int, int, int, Decimal, Decimal]:
    total_demand = sum(week.demand_minutes for week in weeks)
    total_available = sum(week.available_minutes for week in weeks)
    final_backlog = weeks[-1].backlog_minutes if weeks else 0
    breach_weeks = sum(1 for week in weeks if week.breach)
    peak = max((week.utilisation_pct or Decimal(0) for week in weeks), default=Decimal(0))
    standard_week = Decimal(scenario.extra_minutes_per_week or 2400)
    weekly_shortfall = Decimal(final_backlog) / Decimal(max(1, scenario.horizon_weeks))
    required_fte = (weekly_shortfall / standard_week).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return total_demand, total_available, final_backlog, breach_weeks, peak, required_fte


def weekly_inputs(store: Store, scenario: CapacityScenario) -> list[tuple[_date, int, int]]:
    """Weekly (start, base demand, available) before the multiplier.

    The what-if layer re-simulates these inputs under different
    levers; exposing them keeps one demand/availability model.
    """
    return _weekly_inputs(store, scenario)


def summarise_weeks(
    scenario: CapacityScenario, weeks: list[SimulatedWeek]
) -> tuple[int, int, int, int, Decimal, Decimal]:
    """Totals for simulated weeks: demand, available, backlog, breaches, peak, FTE."""
    return _summarise(scenario, weeks)


def run_scenario(
    store: Store,
    *,
    actor: str,
    scenario_id: int,
    run_on: str | None = None,
    multiplier: str | None = None,
) -> CapacityRun:
    """Run a scenario deterministically and save the run with its weeks."""
    scenario = get_scenario(store, scenario_id)
    day = parse_date("run_on", run_on) if run_on else _date.today()
    effective = (
        validation.parse_decimal("multiplier", multiplier)
        if multiplier is not None
        else scenario.demand_multiplier
    )
    if not 0 < effective <= 10:
        raise ValidationError("multiplier must be above 0 and at most 10")
    weeks = simulate_weeks(_weekly_inputs(store, scenario), effective)
    demand, available, backlog, breaches, peak, fte = _summarise(scenario, weeks)
    fields: dict[str, object] = {"scenario_id": scenario_id, "run_on": day.isoformat()}
    fields.update(run_by=actor, demand_multiplier=validation.decimal_text(effective))
    fields.update(total_demand_minutes=demand, total_available_minutes=available)
    fields.update(final_backlog_minutes=backlog, breach_weeks=breaches)
    fields["peak_utilisation_pct"] = validation.decimal_text(peak)
    fields["required_extra_fte"] = validation.decimal_text(fte)
    with store.mutation(actor) as actor:
        run_id = records.insert_fields(store, "capacity_runs", fields)
        for week in weeks:
            row: dict[str, object] = {"run_id": run_id, "week_start": week.week_start.isoformat()}
            row.update(demand_minutes=week.demand_minutes, available_minutes=week.available_minutes)
            row["backlog_minutes"] = week.backlog_minutes
            pct = week.utilisation_pct
            row["utilisation_pct"] = validation.decimal_text(pct) if pct is not None else None
            row["breach"] = 1 if week.breach else 0
            records.insert_fields(store, "capacity_run_weeks", row)
        detail = f"{scenario.code} x{effective} backlog {backlog} breach {breaches}w"
        audit = (store, actor, "capacity_run.create", "capacity_scenario", scenario_id, detail)
        records.audit_change(*audit)
    return get_run(store, run_id)


def get_run(store: Store, run_id: int) -> CapacityRun:
    return records.get_record(store, CapacityRun, "capacity_runs", _RUN, run_id, "capacity run")


def list_runs(store: Store, scenario_id: int) -> list[CapacityRun]:
    get_scenario(store, scenario_id)
    filters = [("scenario_id", scenario_id)]
    return records.list_filtered(store, CapacityRun, "capacity_runs", _RUN, filters, "id")


def run_weeks(store: Store, run_id: int) -> list[CapacityRunWeek]:
    get_run(store, run_id)
    filters = [("run_id", run_id)]
    return records.list_filtered(
        store, CapacityRunWeek, "capacity_run_weeks", _WEEK, filters, "week_start"
    )


class RunComparison(NamedTuple):
    left_run_id: int
    right_run_id: int
    demand_delta_minutes: int
    available_delta_minutes: int
    backlog_delta_minutes: int
    breach_weeks_delta: int
    peak_utilisation_delta_pct: Decimal
    required_fte_delta: Decimal
    verdict: str


def compare_runs(store: Store, left_run_id: int, right_run_id: int) -> RunComparison:
    """Right minus left, with a plain verdict on which plan copes."""
    if left_run_id == right_run_id:
        raise ValidationError("compare needs two different runs")
    left, right = get_run(store, left_run_id), get_run(store, right_run_id)
    if right.final_backlog_minutes < left.final_backlog_minutes:
        verdict = f"run {right.id} ends with less backlog than run {left.id}"
    elif right.final_backlog_minutes > left.final_backlog_minutes:
        verdict = f"run {right.id} ends with more backlog than run {left.id}"
    elif right.breach_weeks != left.breach_weeks:
        fewer = right.id if right.breach_weeks < left.breach_weeks else left.id
        verdict = f"equal final backlog; run {fewer} breaches in fewer weeks"
    else:
        verdict = "runs finish identically on backlog and breach weeks"
    deltas = (
        right.total_demand_minutes - left.total_demand_minutes,
        right.total_available_minutes - left.total_available_minutes,
        right.final_backlog_minutes - left.final_backlog_minutes,
        right.breach_weeks - left.breach_weeks,
    )
    peaks = right.peak_utilisation_pct - left.peak_utilisation_pct
    ftes = right.required_extra_fte - left.required_extra_fte
    return RunComparison(left.id, right.id, *deltas, peaks, ftes, verdict)


class SensitivityRow(NamedTuple):
    multiplier: Decimal
    total_demand_minutes: int
    final_backlog_minutes: int
    breach_weeks: int
    peak_utilisation_pct: Decimal
    required_extra_fte: Decimal


def sensitivity(store: Store, scenario_id: int, multipliers: list[str]) -> list[SensitivityRow]:
    """Re-simulate in memory at each multiplier; nothing is saved."""
    if not multipliers:
        raise ValidationError("sensitivity needs at least one multiplier")
    if len(multipliers) > 20:
        raise ValidationError("sensitivity accepts at most 20 multipliers")
    scenario = get_scenario(store, scenario_id)
    inputs = _weekly_inputs(store, scenario)
    rows: list[SensitivityRow] = []
    for text in multipliers:
        multiplier = validation.parse_decimal("multiplier", text)
        if not 0 < multiplier <= 10:
            raise ValidationError(f"multiplier {text!r} must be above 0 and at most 10")
        weeks = simulate_weeks(inputs, multiplier)
        demand, _available, backlog, breaches, peak, fte = _summarise(scenario, weeks)
        rows.append(SensitivityRow(multiplier, demand, backlog, breaches, peak, fte))
    return rows
