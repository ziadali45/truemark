"""Calibration jobs and their state machine.

received -> scheduled -> in_progress -> awaiting_review -> completed
in_progress/scheduled may pause to on_hold and resume; any non-terminal
state may be cancelled. Completing requires an assigned technician and a
reference standard that was usable on the completion date; the detailed
certificate gate (measurements, nonconformances) lives in certificates.py.
"""

import sqlite3
from datetime import date

from truemark.dates import optional_date, parse_date
from truemark.errors import ConflictError, InvalidTransitionError, NotFoundError, ValidationError
from truemark.instruments import get_instrument
from truemark.money import require_cents
from truemark.specs import CalibrationJob, InstrumentStatus, JobStatus
from truemark.standards import require_usable_standard
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import optional_text, require_actor, require_code

_COLUMNS = (
    "id, code, instrument_id, technician_id, standard_id, status, received_on, "
    "promised_on, completed_on, price_cents, notes, procedure_id"
)

TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.RECEIVED: frozenset({JobStatus.SCHEDULED, JobStatus.CANCELLED}),
    JobStatus.SCHEDULED: frozenset({JobStatus.IN_PROGRESS, JobStatus.ON_HOLD, JobStatus.CANCELLED}),
    JobStatus.IN_PROGRESS: frozenset(
        {JobStatus.ON_HOLD, JobStatus.AWAITING_REVIEW, JobStatus.CANCELLED}
    ),
    JobStatus.ON_HOLD: frozenset({JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.CANCELLED}),
    JobStatus.AWAITING_REVIEW: frozenset(
        {JobStatus.IN_PROGRESS, JobStatus.COMPLETED, JobStatus.CANCELLED}
    ),
    JobStatus.COMPLETED: frozenset(),
    JobStatus.CANCELLED: frozenset(),
}

OPEN_STATUSES = tuple(status for status, nxt in TRANSITIONS.items() if nxt)


def _from_row(row: sqlite3.Row) -> CalibrationJob:
    return CalibrationJob(
        id=int(row["id"]),
        code=str(row["code"]),
        instrument_id=int(row["instrument_id"]),
        technician_id=int(row["technician_id"]) if row["technician_id"] else None,
        standard_id=int(row["standard_id"]) if row["standard_id"] else None,
        status=JobStatus(str(row["status"])),
        received_on=date.fromisoformat(str(row["received_on"])),
        promised_on=(date.fromisoformat(str(row["promised_on"])) if row["promised_on"] else None),
        completed_on=(
            date.fromisoformat(str(row["completed_on"])) if row["completed_on"] else None
        ),
        price_cents=int(row["price_cents"]),
        notes=str(row["notes"]),
        procedure_id=int(row["procedure_id"]) if row["procedure_id"] else None,
    )


def create_job(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_id: int,
    received_on: str,
    technician_id: int | None = None,
    standard_id: int | None = None,
    promised_on: str | None = None,
    price_cents: int = 0,
    notes: str | None = None,
) -> CalibrationJob:
    actor = require_actor(actor)
    code = require_code("code", code)
    received = parse_date("received_on", received_on)
    promised = optional_date("promised_on", promised_on)
    if promised is not None and promised < received:
        raise ValidationError(f"promised_on {promised} is before received_on {received}")
    price_cents = require_cents("price", price_cents)
    notes = optional_text("notes", notes)
    with store.transaction():
        instrument = get_instrument(store, instrument_id)
        if instrument.status is InstrumentStatus.RETIRED:
            raise ConflictError(f"instrument {instrument.code} is retired")
        if technician_id is not None:
            technician = get_technician(store, technician_id)
            if not technician.active:
                raise ConflictError(f"technician {technician.code} is inactive")
        if standard_id is not None:
            require_usable_standard(store, standard_id, on=received)
        if store.query_one("SELECT id FROM calibration_jobs WHERE code = ?", (code,)):
            raise ConflictError(f"job code already exists: {code}")
        job_id = store.insert(
            "INSERT INTO calibration_jobs (code, instrument_id, technician_id, standard_id,"
            " received_on, promised_on, price_cents, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                instrument_id,
                technician_id,
                standard_id,
                received.isoformat(),
                promised.isoformat() if promised else None,
                price_cents,
                notes,
            ),
        )
        store.audit(
            actor=actor, action="job.create", entity_type="job", entity_id=job_id, detail=code
        )
    return get_job(store, job_id)


def get_job(store: Store, job_id: int) -> CalibrationJob:
    row = store.query_one(f"SELECT {_COLUMNS} FROM calibration_jobs WHERE id = ?", (job_id,))
    if row is None:
        raise NotFoundError(f"job not found: {job_id}")
    return _from_row(row)


def get_job_by_code(store: Store, code: str) -> CalibrationJob:
    row = store.query_one(
        f"SELECT {_COLUMNS} FROM calibration_jobs WHERE code = ?", (code.strip(),)
    )
    if row is None:
        raise NotFoundError(f"job not found: {code}")
    return _from_row(row)


def list_jobs(
    store: Store, *, status: JobStatus | None = None, instrument_id: int | None = None
) -> list[CalibrationJob]:
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM calibration_jobs
        WHERE (? IS NULL OR status = ?)
          AND (? IS NULL OR instrument_id = ?)
        ORDER BY received_on, code
        """,
        (
            status.value if status else None,
            status.value if status else None,
            instrument_id,
            instrument_id,
        ),
    )
    return [_from_row(row) for row in rows]


def assign_job(
    store: Store,
    *,
    actor: str,
    job_id: int,
    technician_id: int | None = None,
    standard_id: int | None = None,
) -> CalibrationJob:
    actor = require_actor(actor)
    if technician_id is None and standard_id is None:
        raise ValidationError("assign requires a technician and/or a reference standard")
    with store.transaction():
        job = get_job(store, job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(f"job {job.code} is {job.status.value}; cannot assign")
        if technician_id is not None:
            technician = get_technician(store, technician_id)
            if not technician.active:
                raise ConflictError(f"technician {technician.code} is inactive")
            store.execute(
                "UPDATE calibration_jobs SET technician_id = ? WHERE id = ?",
                (technician_id, job_id),
            )
        if standard_id is not None:
            require_usable_standard(store, standard_id, on=job.received_on)
            store.execute(
                "UPDATE calibration_jobs SET standard_id = ? WHERE id = ?",
                (standard_id, job_id),
            )
        store.audit(
            actor=actor,
            action="job.assign",
            entity_type="job",
            entity_id=job_id,
            detail=f"technician={technician_id} standard={standard_id}",
        )
    return get_job(store, job_id)


def transition_job(
    store: Store,
    *,
    actor: str,
    job_id: int,
    target: JobStatus,
    on: date | None = None,
) -> CalibrationJob:
    actor = require_actor(actor)
    with store.transaction():
        job = get_job(store, job_id)
        allowed = TRANSITIONS[job.status]
        if target not in allowed:
            names = ", ".join(sorted(s.value for s in allowed)) or "none (terminal)"
            raise InvalidTransitionError(
                f"job {job.code} cannot move from {job.status.value} to {target.value}; "
                f"allowed: {names}"
            )
        completed_on: str | None = None
        if target is JobStatus.COMPLETED:
            if job.technician_id is None:
                raise InvalidTransitionError(
                    f"job {job.code} has no technician; assign one before completing"
                )
            if job.standard_id is None:
                raise InvalidTransitionError(
                    f"job {job.code} has no reference standard; assign one before completing"
                )
            completion_day = on or job.received_on
            if completion_day < job.received_on:
                raise ValidationError(
                    f"completed_on {completion_day} is before received_on {job.received_on}"
                )
            require_usable_standard(store, job.standard_id, on=completion_day)
            completed_on = completion_day.isoformat()
        store.execute(
            "UPDATE calibration_jobs SET status = ?,"
            " completed_on = COALESCE(?, completed_on) WHERE id = ?",
            (target.value, completed_on, job_id),
        )
        store.audit(
            actor=actor,
            action=f"job.{target.value}",
            entity_type="job",
            entity_id=job_id,
            detail=f"{job.status.value} -> {target.value}",
        )
    return get_job(store, job_id)
