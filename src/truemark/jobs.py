"""Calibration jobs and their state machine.

received -> scheduled -> in_progress -> awaiting_review -> completed
in_progress/scheduled may pause to on_hold and resume; any non-terminal
state may be cancelled. Completing requires an assigned technician and a
reference standard that was usable on the completion date; the detailed
certificate gate (measurements, nonconformances) lives in certificates.py.
"""

from truemark.authorizations import require_authorized
from truemark.checklists import start_for_procedure
from truemark.competencies import require_competent
from truemark.credit_holds import require_no_credit_hold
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
    audit_change,
    create_coded,
    get_by_code,
    get_record,
    list_page,
    update_fields,
)
from truemark.specs import CalibrationJob, InstrumentStatus, JobStatus
from truemark.standards import require_usable_standard
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import optional_text, require_code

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
    code = require_code("code", code)
    received = parse_date("received_on", received_on)
    promised = optional_date("promised_on", promised_on)
    if promised is not None and promised < received:
        raise ValidationError(f"promised_on {promised} is before received_on {received}")
    price_cents = require_cents("price", price_cents)
    notes = optional_text("notes", notes)
    with store.mutation(actor) as actor:
        instrument = get_instrument(store, instrument_id)
        require_no_credit_hold(store, instrument.customer_id)
        if instrument.status is InstrumentStatus.RETIRED:
            raise ConflictError(f"instrument {instrument.code} is retired")
        if technician_id is not None:
            technician = get_technician(store, technician_id)
            if not technician.active:
                raise ConflictError(f"technician {technician.code} is inactive")
            require_competent(store, technician_id, instrument.instrument_type, on=received)
        if standard_id is not None:
            require_usable_standard(store, standard_id, on=received)
        job_id = create_coded(
            store,
            actor,
            "calibration_jobs",
            "job",
            "job",
            code,
            {
                "instrument_id": instrument_id,
                "technician_id": technician_id,
                "standard_id": standard_id,
                "received_on": received.isoformat(),
                "promised_on": promised.isoformat() if promised else None,
                "price_cents": price_cents,
                "notes": notes,
                "decision_rule": decision_rule.value,
            },
        )
    return get_job(store, job_id)


def get_job(store: Store, job_id: int) -> CalibrationJob:
    return get_record(store, CalibrationJob, "calibration_jobs", _COLUMNS, job_id, "job")


def get_job_by_code(store: Store, code: str) -> CalibrationJob:
    return get_by_code(store, CalibrationJob, "calibration_jobs", _COLUMNS, code, "job")


def list_jobs(
    store: Store,
    *,
    status: JobStatus | None = None,
    instrument_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[CalibrationJob]:
    status_value = status.value if status else None
    jobs_sql = f"SELECT {_COLUMNS} FROM calibration_jobs"
    jobs_sql += " WHERE (? IS NULL OR status = ?) AND (? IS NULL OR instrument_id = ?)"
    jobs_sql += " ORDER BY received_on, code"
    job_params = (status_value, status_value, instrument_id, instrument_id)
    return list_page(store, CalibrationJob, jobs_sql, job_params, page=(limit, offset))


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
    require_authorized(store, technician_id, job.procedure_id, on=job.received_on)


def apply_procedure(store: Store, *, actor: str, job_id: int, procedure_id: int) -> CalibrationJob:
    """Copy a procedure template's points onto a job and link the procedure."""
    with store.mutation(actor) as actor:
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
                (job_id, label, nominal, unit, tolerance_plus, tolerance_minus, uncertainty,
                 parameter)
            SELECT ?, label, nominal, unit, tolerance_plus, tolerance_minus, uncertainty,
                   parameter
            FROM procedure_points WHERE procedure_id = ? ORDER BY sort_order, label
            """,
            (job_id, procedure_id),
        )
        update_fields(store, "calibration_jobs", job_id, {"procedure_id": procedure_id})
        checklists = start_for_procedure(
            store,
            actor=actor,
            job_id=job_id,
            procedure_id=procedure_id,
            on=job.received_on.isoformat(),
        )
        audit_change(
            store,
            actor,
            "job.procedure",
            "job",
            job_id,
            f"{procedure.code}:{len(points)} points, {len(checklists)} checklist(s)",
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
    if technician_id is None and standard_id is None:
        raise ValidationError("assign requires a technician and/or a reference standard")
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise InvalidTransitionError(f"job {job.code} is {job.status.value}; cannot assign")
        if technician_id is not None:
            technician = get_technician(store, technician_id)
            if not technician.active:
                raise ConflictError(f"technician {technician.code} is inactive")
            require_competency(store, job, technician_id)
            instrument = get_instrument(store, job.instrument_id)
            require_competent(store, technician_id, instrument.instrument_type, on=job.received_on)
        if standard_id is not None:
            require_usable_standard(store, standard_id, on=job.received_on)
        assignments = {
            key: value
            for key, value in (("technician_id", technician_id), ("standard_id", standard_id))
            if value is not None
        }
        update_fields(store, "calibration_jobs", job_id, assignments)
        audit_change(
            store,
            actor,
            "job.assign",
            "job",
            job_id,
            f"technician={technician_id} standard={standard_id}",
        )
    return get_job(store, job_id)
