"""Quality objectives: KPI definitions with target and threshold.

An objective states what good looks like (``target_value``), where
management attention starts (``threshold_value``) and how often it
is measured. Direction matters: on-time percentage is better
higher, nonconformance count is better lower, and the threshold
must sit on the worse side of the target or the breach report
would be meaningless. Values are stored as decimal text, never
floats, so a measurement of 95.10 stays exactly 95.10."""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.records import create_coded, get_record, list_filtered
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_decimal,
    require_choice,
    require_code,
    require_text,
)

METRIC_KINDS = ("manual", "on_time_pct", "nc_count", "complaint_count")


class QualityObjective(NamedTuple):
    id: int
    code: str
    name: str
    metric_kind: str
    unit: str
    direction: str
    target_value: Decimal
    threshold_value: Decimal
    period: str
    owner: str
    active: bool = True
    created_by: str = ""
    note: str = ""


class ObjectiveMeasurement(NamedTuple):
    id: int
    objective_id: int
    period_start: date
    period_end: date
    value: Decimal
    source: str
    recorded_by: str
    recorded_on: date
    note: str = ""


_COLUMNS = (
    "id, code, name, metric_kind, unit, direction, target_value, threshold_value,"
    " period, owner, active, created_by, note"
)
_MEASUREMENT_COLUMNS = (
    "id, objective_id, period_start, period_end, value, source, recorded_by, recorded_on, note"
)


def get_objective(store: Store, objective_id: int) -> QualityObjective:
    return get_record(
        store, QualityObjective, "quality_objectives", _COLUMNS, objective_id, "quality objective"
    )


def list_objectives(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[QualityObjective]:
    return list_filtered(
        store,
        QualityObjective,
        "quality_objectives",
        _COLUMNS,
        [("active", 1 if active_only else None)],
        "code",
        (limit, offset),
    )


def create_objective(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    metric_kind: str,
    direction: str,
    target_value: str,
    threshold_value: str,
    period: str,
    owner: str,
    unit: str = "",
    note: str = "",
) -> QualityObjective:
    kind = require_choice("metric_kind", metric_kind, METRIC_KINDS)
    sense = require_choice("direction", direction, ("higher", "lower"))
    cadence = require_choice("period", period, ("monthly", "quarterly"))
    target = parse_decimal("target_value", target_value)
    threshold = parse_decimal("threshold_value", threshold_value)
    if sense == "higher" and threshold >= target:
        raise ValidationError("threshold_value must be below target_value when higher is better")
    if sense == "lower" and threshold <= target:
        raise ValidationError("threshold_value must be above target_value when lower is better")
    if kind == "on_time_pct" and sense != "higher":
        raise ValidationError("on_time_pct objectives are higher-is-better")
    if kind in ("nc_count", "complaint_count") and sense != "lower":
        raise ValidationError(f"{kind} objectives are lower-is-better")
    with store.mutation(actor) as actor:
        objective_id = create_coded(
            store,
            actor,
            "quality_objectives",
            "quality objective",
            "quality_objective",
            require_code("code", code),
            {
                "name": require_text("name", name),
                "metric_kind": kind,
                "unit": optional_text("unit", unit, max_length=32),
                "direction": sense,
                "target_value": decimal_text(target),
                "threshold_value": decimal_text(threshold),
                "period": cadence,
                "owner": require_text("owner", owner, max_length=120),
                "created_by": actor,
                "note": optional_text("note", note, max_length=1000),
            },
        )
    return get_objective(store, objective_id)
