"""Objective measurements: manual entries and computed KPIs.

Manual objectives are recorded by their owner; computed ones
(on-time percentage, nonconformance count, complaint count) are
derived from existing records for the period, never typed in, so
the trend cannot be flattered by hand. One measurement per
objective per period: a wrong value is corrected by retiring the
objective and starting a new series, not by rewriting history.
Periods must align to the objective cadence (calendar month or
quarter), which keeps trend rows comparable.
"""

from datetime import date
from decimal import Decimal

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.objectives import ObjectiveMeasurement, QualityObjective, get_objective
from truemark.store import Store
from truemark.validation import decimal_text, optional_text, parse_decimal

_MEASUREMENT_COLUMNS = (
    "id, objective_id, period_start, period_end, value, source, recorded_by, recorded_on, note"
)


def check_period(objective: QualityObjective, start: date, end: date) -> None:
    if end < start:
        raise ValidationError("period_end is before period_start")
    if start.day != 1:
        raise ValidationError("period_start must be the first day of a month")
    months = 1 if objective.period == "monthly" else 3
    if objective.period == "quarterly" and start.month not in (1, 4, 7, 10):
        raise ValidationError("quarterly period_start must begin a calendar quarter")
    end_month_index = start.month + months - 1
    expected = (start.year + (end_month_index - 1) // 12, (end_month_index - 1) % 12 + 1)
    if (end.year, end.month) != expected or end.day < 28:
        raise ValidationError(f"period_end does not close a {objective.period} period")


def store_measurement(
    store: Store,
    objective: QualityObjective,
    *,
    actor: str,
    start: date,
    end: date,
    value: Decimal,
    source: str,
    recorded_on: date,
    note: str,
) -> ObjectiveMeasurement:
    clash = store.query_one(
        "SELECT id FROM objective_measurements WHERE objective_id = ? AND period_start = ?",
        (objective.id, start.isoformat()),
    )
    if clash is not None:
        raise ConflictError(f"objective {objective.code} already measured for {start.isoformat()}")
    measurement_id = records.insert_fields(
        store,
        "objective_measurements",
        {
            "objective_id": objective.id,
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "value": decimal_text(value),
            "source": source,
            "recorded_by": actor,
            "recorded_on": recorded_on.isoformat(),
            "note": optional_text("note", note, max_length=1000),
        },
    )
    records.audit_change(
        store,
        actor,
        "objective_measurement.record",
        "objective_measurement",
        measurement_id,
        f"{objective.code}:{start.isoformat()}={decimal_text(value)}",
    )
    return records.get_record(
        store,
        ObjectiveMeasurement,
        "objective_measurements",
        _MEASUREMENT_COLUMNS,
        measurement_id,
        "objective measurement",
    )


def record_measurement(
    store: Store,
    *,
    actor: str,
    objective_id: int,
    period_start: str,
    period_end: str,
    value: str,
    recorded_on: str,
    note: str = "",
) -> ObjectiveMeasurement:
    """Manual measurement; computed kinds must use compute_measurement."""
    start = parse_date("period_start", period_start)
    end = parse_date("period_end", period_end)
    measured = parse_decimal("value", value)
    day = parse_date("recorded_on", recorded_on)
    with store.mutation(actor) as actor:
        objective = get_objective(store, objective_id)
        if objective.metric_kind != "manual":
            raise BlockedError(f"objective {objective.code} is {objective.metric_kind}; compute it")
        check_period(objective, start, end)
        return store_measurement(
            store,
            objective,
            actor=actor,
            start=start,
            end=end,
            value=measured,
            source="manual",
            recorded_on=day,
            note=note,
        )


def list_measurements(store: Store, objective_id: int) -> list[ObjectiveMeasurement]:
    get_objective(store, objective_id)
    return records.list_records(
        store,
        ObjectiveMeasurement,
        f"SELECT {_MEASUREMENT_COLUMNS} FROM objective_measurements"
        " WHERE objective_id = ? ORDER BY period_start",
        (objective_id,),
    )


def _computed_value(store: Store, objective: QualityObjective, start: date, end: date) -> Decimal:
    window = (start.isoformat(), end.isoformat())
    if objective.metric_kind == "on_time_pct":
        row = records.require_row(
            store,
            "SELECT COUNT(*) AS total, SUM(completed_on <= promised_on) AS on_time"
            " FROM calibration_jobs WHERE completed_on BETWEEN ? AND ?"
            " AND promised_on IS NOT NULL",
            window,
            "on-time query returned no row",
        )
        total = int(row["total"])
        if total == 0:
            raise BlockedError("no promised jobs completed in this period to measure")
        return (Decimal(int(row["on_time"] or 0)) * 100 / Decimal(total)).quantize(Decimal("0.01"))
    if objective.metric_kind == "nc_count":
        count = records.count_where(
            store, "SELECT COUNT(*) FROM nonconformances WHERE opened_on BETWEEN ? AND ?", window
        )
    else:
        count = records.count_where(
            store, "SELECT COUNT(*) FROM complaints WHERE received_on BETWEEN ? AND ?", window
        )
    return Decimal(count)


def compute_measurement(
    store: Store,
    *,
    actor: str,
    objective_id: int,
    start_on: str,
    end_on: str,
    recorded_on: str,
    note: str = "",
) -> ObjectiveMeasurement:
    """Measure a computed KPI from existing records for one period."""
    start, end = parse_date("period_start", start_on), parse_date("period_end", end_on)
    day = parse_date("recorded_on", recorded_on)
    with store.mutation(actor) as actor:
        objective = get_objective(store, objective_id)
        if objective.metric_kind == "manual":
            raise BlockedError(f"objective {objective.code} is manual; record it instead")
        check_period(objective, start, end)
        value = _computed_value(store, objective, start, end)
        return store_measurement(
            store,
            objective,
            source="computed",
            value=value,
            actor=actor,
            start=start,
            end=end,
            recorded_on=day,
            note=note,
        )


def retire_objective(store: Store, *, actor: str, objective_id: int) -> QualityObjective:
    with store.mutation(actor) as actor:
        objective = get_objective(store, objective_id)
        records.flip_active(
            store,
            actor=actor,
            table="quality_objectives",
            entity_type="quality_objective",
            entity_id=objective_id,
            code=objective.code,
            current=objective.active,
            active=False,
            action="quality_objective.retire",
            inactive_word="retired",
            label="quality objective",
        )
    return get_objective(store, objective_id)
