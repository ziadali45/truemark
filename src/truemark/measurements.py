"""Measurement points on a calibration job.

Quantities are stored as canonical Decimal text so tolerance arithmetic is
exact; floats never touch a measurement.
"""

import sqlite3
from decimal import Decimal

from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.jobs import get_job
from truemark.records import require_row, row_int, row_text
from truemark.specs import JobStatus, MeasurementPoint
from truemark.store import Store
from truemark.validation import decimal_text, parse_decimal, parse_point_spec, require_actor

_COLUMNS = (
    "id, job_id, label, nominal, unit, tolerance_plus, tolerance_minus, "
    "uncertainty, as_found, as_left"
)


def _from_row(row: sqlite3.Row) -> MeasurementPoint:
    return MeasurementPoint(
        id=row_int(row, "id"),
        job_id=row_int(row, "job_id"),
        label=row_text(row, "label"),
        nominal=Decimal(row_text(row, "nominal")),
        unit=row_text(row, "unit"),
        tolerance_plus=Decimal(row_text(row, "tolerance_plus")),
        tolerance_minus=Decimal(row_text(row, "tolerance_minus")),
        uncertainty=Decimal(row_text(row, "uncertainty")),
        as_found=Decimal(row_text(row, "as_found")) if row["as_found"] else None,
        as_left=Decimal(row_text(row, "as_left")) if row["as_left"] else None,
    )


def add_point(
    store: Store,
    *,
    actor: str,
    job_id: int,
    label: str,
    nominal: str,
    unit: str,
    tolerance_plus: str,
    tolerance_minus: str,
    uncertainty: str,
) -> MeasurementPoint:
    actor = require_actor(actor)
    spec = parse_point_spec(
        label=label,
        nominal=nominal,
        unit=unit,
        tolerance_plus=tolerance_plus,
        tolerance_minus=tolerance_minus,
        uncertainty=uncertainty,
    )
    with store.transaction():
        job = get_job(store, job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(
                f"job {job.code} is {job.status.value}; cannot add measurement points"
            )
        clash = store.query_one(
            "SELECT id FROM measurement_points WHERE job_id = ? AND label = ?",
            (job_id, spec.label),
        )
        if clash is not None:
            raise ConflictError(f"measurement label already exists on job {job.code}: {spec.label}")
        point_id = store.insert(
            "INSERT INTO measurement_points (job_id, label, nominal, unit, tolerance_plus,"
            " tolerance_minus, uncertainty) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (job_id, *spec.storage_values()),
        )
        store.audit(
            actor=actor,
            action="measurement.add",
            entity_type="measurement",
            entity_id=point_id,
            detail=f"{job.code}:{spec.label}",
        )
    return get_point(store, point_id)


def get_point(store: Store, point_id: int) -> MeasurementPoint:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM measurement_points WHERE id = ?",
        (point_id,),
        f"measurement point not found: {point_id}",
    )
    return _from_row(row)


def record_reading(
    store: Store, *, actor: str, point_id: int, phase: str, value: str
) -> MeasurementPoint:
    """Record an as-found or as-left reading.

    Readings may be corrected while the job is open, but the audit trail
    keeps every value that was entered, and a completed or cancelled job's
    readings are frozen.
    """
    actor = require_actor(actor)
    if phase not in ("as_found", "as_left"):
        raise ValidationError(f"phase must be 'as_found' or 'as_left', got {phase!r}")
    measured = parse_decimal(phase, value)
    with store.transaction():
        point = get_point(store, point_id)
        job = get_job(store, point.job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(
                f"job {job.code} is {job.status.value}; readings are frozen"
            )
        if phase == "as_left" and point.as_found is None:
            raise ValidationError(
                "as_left reading requires an as_found reading first "
                "(record the condition on arrival before adjustment)"
            )
        if phase == "as_found":
            store.execute(
                "UPDATE measurement_points SET as_found = ? WHERE id = ?",
                (decimal_text(measured), point_id),
            )
        else:
            store.execute(
                "UPDATE measurement_points SET as_left = ? WHERE id = ?",
                (decimal_text(measured), point_id),
            )
        store.audit(
            actor=actor,
            action=f"measurement.{phase}",
            entity_type="measurement",
            entity_id=point_id,
            detail=f"{job.code}:{point.label}={decimal_text(measured)} {point.unit}",
        )
    return get_point(store, point_id)


def list_points(store: Store, job_id: int) -> list[MeasurementPoint]:
    get_job(store, job_id)
    rows = store.query_all(
        f"SELECT {_COLUMNS} FROM measurement_points WHERE job_id = ? ORDER BY label",
        (job_id,),
    )
    return [_from_row(row) for row in rows]
