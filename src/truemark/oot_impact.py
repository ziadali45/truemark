"""Impact assessment for an OOT case: what the drift may have touched.

The suspect population is work on the same instrument inside the
case window, from its previous completed calibration (or explicit
lookback) to the day the case opened. Only current certificates
count, and the case's own job is excluded — its result is the
evidence. An assessment freezes the counts for later audit.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import InvalidTransitionError, ValidationError
from truemark.oot_cases import get_case
from truemark.records import audit_change, from_row, get_record, insert_fields, list_records
from truemark.store import Store
from truemark.validation import optional_text


class OotCertificate(NamedTuple):
    number: str
    issued_on: date
    result: str
    job_code: str
    customer_code: str


class OotJob(NamedTuple):
    job_id: int
    job_code: str
    completed_on: date | None
    customer_code: str
    certificate_number: str


class OotImpact(NamedTuple):
    case_code: str
    window_start: date
    window_end: date
    certificates: tuple[OotCertificate, ...]
    jobs: tuple[OotJob, ...]
    customers: tuple[str, ...]


class OotAssessment(NamedTuple):
    id: int
    case_id: int
    assessed_by: str
    assessed_on: date
    window_start: date
    window_end: date
    certificates_affected: int
    jobs_affected: int
    customers_affected: int
    note: str


def impact(store: Store, case_id: int) -> OotImpact:
    """Current certificates and completed jobs inside the case window."""
    case = get_case(store, case_id)
    start, end = case.window_start.isoformat(), case.opened_on.isoformat()
    bounds = (case.instrument_id, case.job_id, start, end)
    certificate_rows = store.query_all(
        """
        SELECT ct.number, ct.issued_on, ct.result, job.code AS job_code,
               cust.code AS customer_code
        FROM certificates ct
        JOIN calibration_jobs job ON job.id = ct.job_id
        JOIN instruments inst ON inst.id = job.instrument_id
        JOIN customers cust ON cust.id = inst.customer_id
        WHERE job.instrument_id = ? AND job.id != ? AND ct.status = 'current'
          AND ct.issued_on >= ? AND ct.issued_on <= ?
        ORDER BY ct.issued_on, ct.number
        """,
        bounds,
    )
    job_rows = store.query_all(
        """
        SELECT job.id AS job_id, job.code AS job_code, job.completed_on,
               cust.code AS customer_code,
               COALESCE(ct.number, '') AS certificate_number
        FROM calibration_jobs job
        JOIN instruments inst ON inst.id = job.instrument_id
        JOIN customers cust ON cust.id = inst.customer_id
        LEFT JOIN certificates ct ON ct.job_id = job.id AND ct.status = 'current'
        WHERE job.instrument_id = ? AND job.id != ? AND job.status = 'completed'
          AND job.completed_on >= ? AND job.completed_on <= ?
        ORDER BY job.completed_on, job.code
        """,
        bounds,
    )
    certificates = tuple(from_row(OotCertificate, row) for row in certificate_rows)
    jobs = tuple(from_row(OotJob, row) for row in job_rows)
    customers = tuple(
        sorted({row.customer_code for row in certificates} | {row.customer_code for row in jobs})
    )
    return OotImpact(case.code, case.window_start, case.opened_on, certificates, jobs, customers)


def assess_case(
    store: Store, *, actor: str, case_id: int, assessed_on: str, note: str | None = None
) -> OotAssessment:
    """Snapshot the affected counts; a closed case cannot be reassessed."""
    assessed = parse_date("assessed_on", assessed_on)
    with store.mutation(actor) as actor:
        case = get_case(store, case_id)
        if case.status == "closed":
            raise InvalidTransitionError(f"OOT case {case.code} is closed; cannot assess")
        if assessed < case.opened_on:
            raise ValidationError(f"assessed_on {assessed} is before opened_on {case.opened_on}")
        report = impact(store, case_id)
        counts = dict(
            certificates_affected=len(report.certificates),
            jobs_affected=len(report.jobs),
            customers_affected=len(report.customers),
        )
        assessment_id = insert_fields(
            store,
            "oot_assessments",
            dict(
                case_id=case_id,
                assessed_by=actor,
                assessed_on=assessed.isoformat(),
                window_start=report.window_start.isoformat(),
                window_end=report.window_end.isoformat(),
                note=optional_text("note", note),
                **counts,
            ),
        )
        audit_change(
            store,
            actor,
            "oot.assess",
            "oot_case",
            case_id,
            f"{case.code}:certs={len(report.certificates)}:jobs={len(report.jobs)}",
        )
    return get_assessment(store, assessment_id)


_ASSESSMENT_COLUMNS = (
    "id, case_id, assessed_by, assessed_on, window_start, window_end,"
    " certificates_affected, jobs_affected, customers_affected, note"
)


def get_assessment(store: Store, assessment_id: int) -> OotAssessment:
    return get_record(
        store,
        OotAssessment,
        "oot_assessments",
        _ASSESSMENT_COLUMNS,
        assessment_id,
        "OOT assessment",
    )


def list_assessments(store: Store, case_id: int) -> list[OotAssessment]:
    get_case(store, case_id)
    sql = f"SELECT {_ASSESSMENT_COLUMNS} FROM oot_assessments WHERE case_id = ? ORDER BY id"
    return list_records(store, OotAssessment, sql, (case_id,))
