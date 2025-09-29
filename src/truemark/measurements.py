"""Measurement points on a calibration job.

Quantities are stored as canonical Decimal text so tolerance arithmetic is
exact; floats never touch a measurement.
"""

from truemark.entry_rules import validate_reading
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.jobs import get_job
from truemark.records import audit_change, from_row, insert_fields, list_records, require_row
from truemark.specs import JobStatus, MeasurementPoint
from truemark.store import Store
from truemark.validation import decimal_text, parse_decimal, parse_point_spec

_COLUMNS = (
    "id, job_id, label, nominal, unit, tolerance_plus, tolerance_minus, "
    "uncertainty, as_found, as_left, parameter"
)
_PHASE_COLUMNS = {"as_found": "as_found", "as_left": "as_left"}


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
    parameter: str = "",
) -> MeasurementPoint:
    spec = parse_point_spec(
        label=label,
        nominal=nominal,
        unit=unit,
        tolerance_plus=tolerance_plus,
        tolerance_minus=tolerance_minus,
        uncertainty=uncertainty,
    )
    with store.mutation(actor) as actor:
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
        label, nominal, unit, tol_plus, tol_minus, uncertainty = spec.storage_values()
        point_id = insert_fields(
            store,
            "measurement_points",
            {
                "job_id": job_id,
                "label": label,
                "nominal": nominal,
                "unit": unit,
                "tolerance_plus": tol_plus,
                "tolerance_minus": tol_minus,
                "uncertainty": uncertainty,
                "parameter": parameter.strip(),
            },
        )
        audit_change(
            store, actor, "measurement.add", "measurement", point_id, f"{job.code}:{spec.label}"
        )
    return get_point(store, point_id)


def get_point(store: Store, point_id: int) -> MeasurementPoint:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM measurement_points WHERE id = ?",
        (point_id,),
        f"measurement point not found: {point_id}",
    )
    return from_row(MeasurementPoint, row)


def record_reading(
    store: Store, *, actor: str, point_id: int, phase: str, value: str
) -> MeasurementPoint:
    """Record an as-found or as-left reading.

    Readings may be corrected while the job is open, but the audit trail
    keeps every value that was entered, and a completed or cancelled job's
    readings are frozen.
    """
    if phase not in ("as_found", "as_left"):
        raise ValidationError(f"phase must be 'as_found' or 'as_left', got {phase!r}")
    measured = parse_decimal(phase, value)
    with store.mutation(actor) as actor:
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
        validate_reading(store, parameter=point.parameter, unit=point.unit, value=value)
        column = _PHASE_COLUMNS[phase]
        store.execute(
            f"UPDATE measurement_points SET {column} = ? WHERE id = ?",
            (decimal_text(measured), point_id),
        )
        audit_change(
            store,
            actor,
            f"measurement.{phase}",
            "measurement",
            point_id,
            f"{job.code}:{point.label}={decimal_text(measured)} {point.unit}",
        )
    return get_point(store, point_id)


def list_points(store: Store, job_id: int) -> list[MeasurementPoint]:
    get_job(store, job_id)
    return list_records(
        store,
        MeasurementPoint,
        f"SELECT {_COLUMNS} FROM measurement_points WHERE job_id = ? ORDER BY label",
        (job_id,),
    )
