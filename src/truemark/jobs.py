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
from truemark.decisions import DecisionRule
from truemark.errors import (
    BlockedError,
    CompetencyError,
    ConflictError,
    InvalidTransitionError,
    ValidationError,
)
from truemark.instruments import get_instrument
from truemark.money import require_cents
from truemark.procedures import get_procedure, list_procedure_points
from truemark.records import (
    audit_created,
    ensure_unique_code,
    require_row,
    row_day,
    row_int,
    row_optional_day,
    row_optional_int,
    row_text,
)
from truemark.specs import CalibrationJob, InstrumentStatus, JobStatus
from truemark.standards import require_usable_standard
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import optional_text, page_clause, require_actor, require_code

_COLUMNS = (
    "id, code, instrument_id, technician_id, standard_id, status, received_on, "
    "promised_on, completed_on, price_cents, notes, procedure_id, decision_rule"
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
        id=row_int(row, "id"),
        code=row_text(row, "code"),
        instrument_id=row_int(row, "instrument_id"),
        technician_id=row_optional_int(row, "technician_id"),
        standard_id=row_optional_int(row, "standard_id"),
        status=JobStatus(row_text(row, "status")),
        received_on=row_day(row, "received_on"),
        promised_on=row_optional_day(row, "promised_on"),
        completed_on=row_optional_day(row, "completed_on"),
        price_cents=row_int(row, "price_cents"),
        notes=row_text(row, "notes"),
        procedure_id=row_optional_int(row, "procedure_id"),
        decision_rule=row_text(row, "decision_rule"),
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
    decision_rule: DecisionRule = DecisionRule.GUARD_BAND,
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
        ensure_unique_code(store, "calibration_jobs", code, "job")
        job_id = store.insert(
            "INSERT INTO calibration_jobs (code, instrument_id, technician_id, standard_id,"
            " received_on, promised_on, price_cents, notes, decision_rule)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                instrument_id,
                technician_id,
                standard_id,
                received.isoformat(),
                promised.isoformat() if promised else None,
                price_cents,
                notes,
                decision_rule.value,
            ),
        )
        audit_created(store, actor=actor, entity_type="job", entity_id=job_id, code=code)
    return get_job(store, job_id)


def get_job(store: Store, job_id: int) -> CalibrationJob:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM calibration_jobs WHERE id = ?",
        (job_id,),
        f"job not found: {job_id}",
    )
    return _from_row(row)


def get_job_by_code(store: Store, code: str) -> CalibrationJob:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM calibration_jobs WHERE code = ?",
        (code.strip(),),
        f"job not found: {code}",
    )
    return _from_row(row)


def list_jobs(
    store: Store,
    *,
    status: JobStatus | None = None,
    instrument_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[CalibrationJob]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM calibration_jobs
        WHERE (? IS NULL OR status = ?)
          AND (? IS NULL OR instrument_id = ?)
        ORDER BY received_on, code{clause}
        """,
        (
            status.value if status else None,
            status.value if status else None,
            instrument_id,
            instrument_id,
            *page_params,
        ),
    )
    return [_from_row(row) for row in rows]


def require_competency(store: Store, job: CalibrationJob, technician_id: int) -> None:
    """Refuse a technician below the job procedure's required competency."""
    if job.procedure_id is None:
        return
    procedure = get_procedure(store, job.procedure_id)
    technician = get_technician(store, technician_id)
    if technician.competency_level < procedure.required_competency:
        raise CompetencyError(
            f"technician {technician.code} competency {technician.competency_level} is below "
            f"procedure {procedure.code} requirement {procedure.required_competency} "
            f"for job {job.code}"
        )


def apply_procedure(store: Store, *, actor: str, job_id: int, procedure_id: int) -> CalibrationJob:
    """Copy a procedure template's points onto a job and link the procedure."""
    actor = require_actor(actor)
    with store.transaction():
        job = get_job(store, job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(
                f"job {job.code} is {job.status.value}; cannot apply a procedure"
            )
        if job.procedure_id is not None:
            existing = get_procedure(store, job.procedure_id)
            raise ConflictError(f"job {job.code} already follows procedure {existing.code}")
        procedure = get_procedure(store, procedure_id)
        if not procedure.active:
            raise BlockedError(f"procedure {procedure.code} is inactive")
        instrument = get_instrument(store, job.instrument_id)
        if instrument.instrument_type != procedure.instrument_type:
            raise BlockedError(
                f"procedure {procedure.code} is for instrument type "
                f"{procedure.instrument_type!r}, job {job.code} instrument "
                f"{instrument.code} has type {instrument.instrument_type!r}"
            )
        points = list_procedure_points(store, procedure_id)
        if not points:
            raise BlockedError(f"procedure {procedure.code} has no template points")
        clash = store.query_one(
            """
            SELECT pp.label FROM procedure_points pp
            JOIN measurement_points mp
              ON mp.job_id = ? AND mp.label = pp.label
            WHERE pp.procedure_id = ? LIMIT 1
            """,
            (job_id, procedure_id),
        )
        if clash is not None:
            raise ConflictError(
                f"job {job.code} already has a measurement point labelled {clash['label']}"
            )
        if job.technician_id is not None:
            require_competency(store, job._replace(procedure_id=procedure_id), job.technician_id)
        store.execute(
            """
            INSERT INTO measurement_points
                (job_id, label, nominal, unit, tolerance_plus, tolerance_minus, uncertainty)
            SELECT ?, label, nominal, unit, tolerance_plus, tolerance_minus, uncertainty
            FROM procedure_points WHERE procedure_id = ? ORDER BY sort_order, label
            """,
            (job_id, procedure_id),
        )
        store.execute(
            "UPDATE calibration_jobs SET procedure_id = ? WHERE id = ?", (procedure_id, job_id)
        )
        store.audit(
            actor=actor,
            action="job.procedure",
            entity_type="job",
            entity_id=job_id,
            detail=f"{procedure.code}:{len(points)} points",
        )
    return get_job(store, job_id)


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
            require_competency(store, job, technician_id)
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
            require_competency(store, job, job.technician_id)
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


def set_decision_rule(
    store: Store, *, actor: str, job_id: int, rule: DecisionRule
) -> CalibrationJob:
    """Record which decision rule a job will be certified under.

    The rule may change while the job is open; once completed (or
    cancelled) it is frozen, because changing it after the fact would
    rewrite the basis of the result.
    """
    actor = require_actor(actor)
    with store.transaction():
        job = get_job(store, job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(
                f"job {job.code} is {job.status.value}; decision rule is frozen"
            )
        if job.decision_rule == rule.value:
            raise ConflictError(f"job {job.code} already uses decision rule {rule.value}")
        store.execute(
            "UPDATE calibration_jobs SET decision_rule = ? WHERE id = ?",
            (rule.value, job_id),
        )
        store.audit(
            actor=actor,
            action="job.decision_rule",
            entity_type="job",
            entity_id=job_id,
            detail=f"{job.decision_rule} -> {rule.value}",
        )
    return get_job(store, job_id)
