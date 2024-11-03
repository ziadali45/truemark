"""Certificate issuance gate.

A certificate may only be issued for a completed job whose reference
standard was usable on the issue date, with no open nonconformances and at
least one measured point. The result is the guard-banded overall decision;
a fail or indeterminate result is still certifiable (it is the honest
outcome), but an unmeasured job is not.
"""

import sqlite3
from datetime import date

from truemark.dates import add_months, parse_date
from truemark.decisions import overall_decision
from truemark.errors import BlockedError, ConflictError, NotFoundError, OpenNonconformanceError
from truemark.instruments import get_instrument, record_calibration
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.nonconformances import open_count_for_job
from truemark.specs import CalibrationJob, Certificate, Decision, JobStatus
from truemark.standards import require_usable_standard
from truemark.store import Store
from truemark.validation import page_clause, require_actor, require_code

_COLUMNS = "id, job_id, number, issued_on, issued_by, result, next_due_on"


def check_issuable(store: Store, job_id: int, *, issued_on: date) -> Decision:
    """Return the overall decision, or raise the specific blocking error."""
    return _check_issuable_job(store, get_job(store, job_id), issued_on=issued_on)


def _check_issuable_job(store: Store, job: CalibrationJob, *, issued_on: date) -> Decision:
    job_id = job.id
    if job.status is not JobStatus.COMPLETED:
        raise BlockedError(
            f"job {job.code} is {job.status.value}; only completed jobs can be certified"
        )
    if job.standard_id is None:
        raise BlockedError(f"job {job.code} has no reference standard")
    require_usable_standard(store, job.standard_id, on=issued_on)
    open_count = open_count_for_job(store, job_id)
    if open_count:
        raise OpenNonconformanceError(
            f"job {job.code} has {open_count} open nonconformance(s); "
            "close them before issuing a certificate"
        )
    points = list_points(store, job_id)
    if not points:
        raise BlockedError(f"job {job.code} has no measurement points")
    if all(point.as_found is None and point.as_left is None for point in points):
        raise BlockedError(f"job {job.code} has no recorded readings")
    return overall_decision(points)


def _from_row(row: sqlite3.Row) -> Certificate:
    return Certificate(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        number=str(row["number"]),
        issued_on=date.fromisoformat(str(row["issued_on"])),
        issued_by=str(row["issued_by"]),
        result=Decision(str(row["result"])),
        next_due_on=date.fromisoformat(str(row["next_due_on"])),
    )


def issue_certificate(
    store: Store, *, actor: str, job_id: int, number: str, issued_on: str
) -> Certificate:
    """Issue the certificate and advance the instrument's due date atomically."""
    actor = require_actor(actor)
    number = require_code("number", number)
    issued = parse_date("issued_on", issued_on)
    with store.transaction():
        job = get_job(store, job_id)
        result = _check_issuable_job(store, job, issued_on=issued)
        if job.completed_on is not None and issued < job.completed_on:
            raise BlockedError(f"issued_on {issued} is before job completion {job.completed_on}")
        if store.query_one(
            "SELECT id FROM certificates WHERE job_id = ? OR number = ?", (job_id, number)
        ):
            raise ConflictError(f"certificate already exists for job {job.code} or number {number}")
        instrument = get_instrument(store, job.instrument_id)
        calibration_day = job.completed_on or issued
        next_due = add_months(calibration_day, instrument.interval_months)
        certificate_id = store.insert(
            "INSERT INTO certificates (job_id, number, issued_on, issued_by, result,"
            " next_due_on) VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, number, issued.isoformat(), actor, result.value, next_due.isoformat()),
        )
        record_calibration(
            store, actor=actor, instrument_id=instrument.id, calibrated_on=calibration_day
        )
        store.audit(
            actor=actor,
            action="certificate.issue",
            entity_type="certificate",
            entity_id=certificate_id,
            detail=f"{number}:{job.code}:{result.value}",
        )
    return get_certificate(store, certificate_id)


def get_certificate(store: Store, certificate_id: int) -> Certificate:
    row = store.query_one(f"SELECT {_COLUMNS} FROM certificates WHERE id = ?", (certificate_id,))
    if row is None:
        raise NotFoundError(f"certificate not found: {certificate_id}")
    return _from_row(row)


def list_certificates(
    store: Store, *, limit: int | None = None, offset: int = 0
) -> list[Certificate]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"SELECT {_COLUMNS} FROM certificates ORDER BY issued_on, number{clause}",
        page_params,
    )
    return [_from_row(row) for row in rows]
