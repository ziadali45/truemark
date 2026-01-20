"""Replicate readings behind a measurement point.

A calibration point is often read several times and the reported
as-found/as-left value derived from the set. The point row keeps
that single decided value; replicates keep every reading in the
set, in entry order, so a statistical review (Grubbs/Dixon) can
be run — and re-run — against the evidence rather than against a
summary someone typed. Replicates freeze with the job, exactly
like the point readings they support.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.entry_rules import validate_reading
from truemark.errors import InvalidTransitionError, ValidationError
from truemark.jobs import get_job
from truemark.measurements import get_point
from truemark.records import audit_change, get_record, insert_fields, list_records
from truemark.specs import JobStatus
from truemark.store import Store
from truemark.validation import decimal_text, optional_text, parse_decimal, require_choice

PHASES = ("as_found", "as_left")
_COLUMNS = "id, point_id, phase, value, recorded_by, recorded_on, note"


class Replicate(NamedTuple):
    id: int
    point_id: int
    phase: str
    value: Decimal
    recorded_by: str
    recorded_on: date
    note: str


class ReplicateSummary(NamedTuple):
    point_id: int
    phase: str
    sample_size: int
    mean: Decimal | None
    sample_sd: Decimal | None
    minimum: Decimal | None
    maximum: Decimal | None
    value_range: Decimal | None
    rsd_pct: Decimal | None


def add_replicate(
    store: Store,
    *,
    actor: str,
    point_id: int,
    phase: str,
    value: str,
    recorded_on: str,
    note: str = "",
) -> Replicate:
    """Record one replicate reading; entry rules apply as to readings."""
    chosen = require_choice("phase", phase, PHASES)
    measured = parse_decimal("value", value)
    day = parse_date("recorded_on", recorded_on)
    with store.mutation(actor) as actor:
        point = get_point(store, point_id)
        job = get_job(store, point.job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(
                f"job {job.code} is {job.status.value}; replicates are frozen"
            )
        if chosen == "as_left" and point.as_found is None:
            raise ValidationError(
                "as_left replicates require an as_found reading first "
                "(record the condition on arrival before adjustment)"
            )
        validate_reading(store, parameter=point.parameter, unit=point.unit, value=value)
        replicate_id = insert_fields(
            store,
            "measurement_replicates",
            {
                "point_id": point_id,
                "phase": chosen,
                "value": decimal_text(measured),
                "recorded_by": actor,
                "recorded_on": day.isoformat(),
                "note": optional_text("note", note),
            },
        )
        audit_change(
            store,
            actor,
            f"measurement.replicate.{chosen}",
            "measurement",
            point_id,
            f"{job.code}:{point.label}={decimal_text(measured)} {point.unit}",
        )
    return get_replicate(store, replicate_id)


def get_replicate(store: Store, replicate_id: int) -> Replicate:
    return get_record(
        store, Replicate, "measurement_replicates", _COLUMNS, replicate_id, "replicate"
    )


def list_replicates(store: Store, point_id: int, *, phase: str | None = None) -> list[Replicate]:
    """Replicates in entry order, optionally for one phase only."""
    get_point(store, point_id)
    chosen = require_choice("phase", phase, PHASES) if phase is not None else None
    return list_records(
        store,
        Replicate,
        f"SELECT {_COLUMNS} FROM measurement_replicates"
        " WHERE point_id = ? AND (? IS NULL OR phase = ?) ORDER BY id",
        (point_id, chosen, chosen),
    )


def replicate_values(store: Store, point_id: int, *, phase: str) -> list[Decimal]:
    """Just the values of one phase, in entry order, for review."""
    return [row.value for row in list_replicates(store, point_id, phase=phase)]


def replicate_summary(store: Store, point_id: int, *, phase: str) -> ReplicateSummary:
    """Count, mean, sample sd, range and relative sd of one set.

    An empty set is a legitimate answer (count 0, statistics
    ``None``), not an error: the summary is how an operator checks
    whether enough replicates exist to review at all.
    """
    chosen = require_choice("phase", phase, PHASES)
    values = replicate_values(store, point_id, phase=chosen)
    if not values:
        return ReplicateSummary(point_id, chosen, 0, None, None, None, None, None, None)
    mean = sum(values, Decimal(0)) / len(values)
    sample_sd: Decimal | None = None
    if len(values) >= 2:
        variance = sum(((value - mean) ** 2 for value in values), Decimal(0)) / (len(values) - 1)
        sample_sd = variance.sqrt()
    rsd_pct: Decimal | None = None
    if sample_sd is not None and mean != 0:
        rsd_pct = abs(sample_sd / mean * 100)
    return ReplicateSummary(
        point_id=point_id,
        phase=chosen,
        sample_size=len(values),
        mean=mean,
        sample_sd=sample_sd,
        minimum=min(values),
        maximum=max(values),
        value_range=max(values) - min(values),
        rsd_pct=rsd_pct,
    )
