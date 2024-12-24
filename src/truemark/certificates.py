"""Certificate issuance gate.

A certificate may only be issued for a completed job whose reference
standard was usable on the issue date, with no open nonconformances and at
least one measured point. The result is the guard-banded overall decision;
a fail or indeterminate result is still certifiable (it is the honest
outcome), but an unmeasured job is not.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.actors import registry_active
from truemark.actors_policy import require_role, segregation_enabled
from truemark.budgets import list_components, procedure_budget
from truemark.dates import add_months, parse_date
from truemark.decisions import DecisionRule, overall_decision
from truemark.errors import BlockedError, ConflictError, NotFoundError, OpenNonconformanceError
from truemark.instruments import get_instrument, record_calibration
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.nonconformances import open_count_for_job
from truemark.records import audit_change, from_row, list_records
from truemark.specs import CalibrationJob, Certificate, Decision, JobStatus
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.traceability import validate_chain
from truemark.validation import decimal_text, page_clause, require_code

COLUMNS = (
    "id, job_id, number, issued_on, issued_by, result, next_due_on, decision_rule, "
    "combined_uncertainty, expanded_uncertainty, coverage_factor, uncertainty_unit, "
    "supersedes_id, amendment_reason, status"
)
_COLUMNS = COLUMNS


class SnapshotComponent(NamedTuple):
    """One budget component as frozen on an issued certificate."""

    name: str
    kind: str
    distribution: str
    estimate: Decimal
    sensitivity: Decimal
    standard_uncertainty: Decimal
    contribution: Decimal
    source: str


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
    # The whole traceability chain must be intact on the issue date,
    # not just the working standard itself.
    validate_chain(store, job.standard_id, on=issued_on)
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
    return overall_decision(points, rule=DecisionRule(job.decision_rule))


def _check_issuer(store: Store, actor: str, job: CalibrationJob) -> None:
    """Role and segregation gate, active only with a registry in use.

    Issuing needs a reviewer or admin. With segregation of duties
    enabled the issuer must differ from the job's technician, where
    identity is the shared code (actor ``alice`` is technician
    ``alice``).
    """
    if not registry_active(store):
        return
    require_role(store, actor, ("reviewer", "admin"), "issue certificates")
    if segregation_enabled(store) and job.technician_id is not None:
        technician = get_technician(store, job.technician_id)
        if technician.code == actor:
            raise BlockedError(
                f"segregation of duties: {actor!r} calibrated job {job.code} "
                "and cannot issue its certificate"
            )


def issue_certificate(
    store: Store,
    *,
    actor: str,
    job_id: int,
    number: str,
    issued_on: str,
    coverage_factor: Decimal = Decimal(2),
) -> Certificate:
    """Issue the certificate and advance the instrument's due date atomically.

    The job's decision rule and, when its procedure has an uncertainty
    budget, a frozen snapshot of that budget (components, combined and
    expanded uncertainty) are recorded on the certificate. A job with
    no budget snapshots honestly empty uncertainty fields rather than
    invented numbers.
    """
    number = require_code("number", number)
    issued = parse_date("issued_on", issued_on)
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        _check_issuer(store, actor, job)
        result = _check_issuable_job(store, job, issued_on=issued)
        if job.completed_on is not None and issued < job.completed_on:
            raise BlockedError(f"issued_on {issued} is before job completion {job.completed_on}")
        if store.query_one(
            "SELECT id FROM certificates WHERE (job_id = ? AND status = 'current') OR number = ?",
            (job_id, number),
        ):
            raise ConflictError(f"certificate already exists for job {job.code} or number {number}")
        instrument = get_instrument(store, job.instrument_id)
        calibration_day = job.completed_on or issued
        next_due = add_months(calibration_day, instrument.interval_months)
        budget = None
        if job.procedure_id is not None and list_components(store, job.procedure_id):
            budget = procedure_budget(store, job.procedure_id, coverage_factor=coverage_factor)
        certificate_id = store.insert(
            "INSERT INTO certificates (job_id, number, issued_on, issued_by, result,"
            " next_due_on, decision_rule, combined_uncertainty, expanded_uncertainty,"
            " coverage_factor, uncertainty_unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                job_id,
                number,
                issued.isoformat(),
                actor,
                result.value,
                next_due.isoformat(),
                job.decision_rule,
                decimal_text(budget.result.combined) if budget else None,
                decimal_text(budget.result.expanded_reported) if budget else None,
                decimal_text(coverage_factor) if budget else None,
                budget.unit if budget else "",
            ),
        )
        if budget is not None and job.procedure_id is not None:
            _snapshot_components(store, certificate_id, job.procedure_id)
        record_calibration(
            store, actor=actor, instrument_id=instrument.id, calibrated_on=calibration_day
        )
        audit_change(
            store,
            actor,
            "certificate.issue",
            "certificate",
            certificate_id,
            f"{number}:{job.code}:{result.value}",
        )
    return get_certificate(store, certificate_id)


def get_certificate(store: Store, certificate_id: int) -> Certificate:
    row = store.query_one(f"SELECT {_COLUMNS} FROM certificates WHERE id = ?", (certificate_id,))
    if row is None:
        raise NotFoundError(f"certificate not found: {certificate_id}")
    return from_row(Certificate, row)


def list_certificates(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[Certificate]:
    clause, page_params = page_clause(limit, offset)
    where = ""
    params: tuple[object, ...] = page_params
    if status is not None:
        if status not in ("current", "superseded", "void"):
            raise BlockedError(f"unknown certificate status: {status!r}")
        where = " WHERE status = ?"
        params = (status, *page_params)
    return list_records(
        store,
        Certificate,
        f"SELECT {_COLUMNS} FROM certificates{where} ORDER BY issued_on, number{clause}",
        params,
    )


def _snapshot_components(store: Store, certificate_id: int, procedure_id: int) -> None:
    for stored in list_components(store, procedure_id):
        component = stored.component
        store.insert(
            "INSERT INTO certificate_budget_components (certificate_id, name, kind,"
            " distribution, estimate, sensitivity, standard_uncertainty, contribution,"
            " source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                certificate_id,
                component.name,
                component.kind.value,
                component.distribution.value,
                decimal_text(component.estimate),
                decimal_text(component.sensitivity),
                decimal_text(component.standard_uncertainty),
                decimal_text(component.contribution),
                stored.source,
            ),
        )


def list_snapshot_components(store: Store, certificate_id: int) -> list[SnapshotComponent]:
    """Budget components frozen on a certificate; empty when none recorded."""
    get_certificate(store, certificate_id)
    return list_records(
        store,
        SnapshotComponent,
        "SELECT name, kind, distribution, estimate, sensitivity, standard_uncertainty,"
        " contribution, source FROM certificate_budget_components"
        " WHERE certificate_id = ? ORDER BY name",
        (certificate_id,),
    )
