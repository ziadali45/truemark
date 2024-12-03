"""Register reports: standard usage, histories, timelines and registers.

These are the listings an auditor asks for, each in one set-based query
with the related codes joined in rather than stitched together by the
caller.
"""

from datetime import date
from typing import NamedTuple

from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.records import list_records
from truemark.reports_common import validate_choice, validate_range
from truemark.store import Store


class StandardUsage(NamedTuple):
    standard_id: int
    code: str
    active: bool
    expires_on: date
    jobs: int
    open_jobs: int
    completed_jobs: int
    certificates: int
    last_used_on: date | None


def standard_usage(store: Store) -> list[StandardUsage]:
    """How much work each reference standard has supported.

    Standards never used appear with zero counts, which is how an
    unused or newly registered standard is spotted. Most used first.
    """
    return list_records(
        store,
        StandardUsage,
        """
        SELECT s.id AS standard_id, s.code, s.active, s.expires_on,
               COUNT(DISTINCT j.id) AS jobs,
               COUNT(DISTINCT CASE WHEN j.status NOT IN ('completed', 'cancelled')
                                   THEN j.id END) AS open_jobs,
               COUNT(DISTINCT CASE WHEN j.status = 'completed' THEN j.id END)
                   AS completed_jobs,
               COUNT(DISTINCT cert.id) AS certificates,
               MAX(j.received_on) AS last_used_on
        FROM reference_standards s
        LEFT JOIN calibration_jobs j ON j.standard_id = s.id
        LEFT JOIN certificates cert ON cert.job_id = j.id
        GROUP BY s.id, s.code, s.active, s.expires_on
        ORDER BY jobs DESC, s.code
        """,
    )


class InstrumentHistoryEntry(NamedTuple):
    job_code: str
    status: str
    received_on: date
    promised_on: date | None
    completed_on: date | None
    technician_code: str
    standard_code: str
    certificate_number: str
    certificate_result: str
    price_cents: int


def instrument_history(store: Store, *, instrument_id: int) -> list[InstrumentHistoryEntry]:
    """Every calibration job for one instrument, newest first.

    Certificate and assignment codes are blank when a job has not
    reached that stage, so the timeline shows gaps honestly rather
    than dropping unfinished work. Unknown instruments are refused.
    """
    get_instrument(store, instrument_id)
    return list_records(
        store,
        InstrumentHistoryEntry,
        """
        SELECT j.code AS job_code, j.status, j.received_on, j.promised_on,
               j.completed_on, COALESCE(t.code, '') AS technician_code,
               COALESCE(s.code, '') AS standard_code,
               COALESCE(cert.number, '') AS certificate_number,
               COALESCE(cert.result, '') AS certificate_result,
               j.price_cents
        FROM calibration_jobs j
        LEFT JOIN technicians t ON t.id = j.technician_id
        LEFT JOIN reference_standards s ON s.id = j.standard_id
        LEFT JOIN certificates cert ON cert.job_id = j.id
        WHERE j.instrument_id = ?
        ORDER BY j.received_on DESC, j.id DESC
        """,
        (instrument_id,),
    )


class JobTimelineEntry(NamedTuple):
    created_at: str
    actor: str
    action: str
    entity_type: str
    detail: str


def job_timeline(store: Store, *, job_id: int) -> list[JobTimelineEntry]:
    """Audit timeline for one job and the records it produced.

    Includes the job itself plus its measurement points, certificates
    and nonconformances, oldest first, so a reviewer can replay what
    happened without stitching four audit queries together. Unknown
    jobs are refused.
    """
    get_job(store, job_id)
    return list_records(
        store,
        JobTimelineEntry,
        """
        SELECT created_at, actor, action, entity_type, detail
        FROM audit_entries
        WHERE (entity_type = 'job' AND entity_id = ?)
           OR (entity_type = 'measurement'
               AND entity_id IN (SELECT id FROM measurement_points WHERE job_id = ?))
           OR (entity_type = 'certificate'
               AND entity_id IN (SELECT id FROM certificates WHERE job_id = ?))
           OR (entity_type = 'nonconformance'
               AND entity_id IN (SELECT id FROM nonconformances WHERE job_id = ?))
        ORDER BY id
        """,
        (job_id, job_id, job_id, job_id),
    )


class CertificateRegisterEntry(NamedTuple):
    number: str
    issued_on: date
    issued_by: str
    result: str
    job_code: str
    instrument_code: str
    customer_code: str
    technician_code: str
    standard_code: str
    next_due_on: date


def certificate_register(
    store: Store, *, start: date, end: date, result: str | None = None
) -> list[CertificateRegisterEntry]:
    """Certificates issued in a date range, newest first.

    This is the register an auditor asks for: every certificate with
    the job, instrument, customer, technician and reference standard
    behind it, in one set-based query. ``result`` optionally filters
    to pass, fail or indeterminate; anything else is refused.
    """
    validate_range(start, end)
    validate_choice(result, field="result", choices=("pass", "fail", "indeterminate"))
    return list_records(
        store,
        CertificateRegisterEntry,
        """
        SELECT cert.number, cert.issued_on, cert.issued_by, cert.result,
               j.code AS job_code, i.code AS instrument_code,
               c.code AS customer_code, COALESCE(t.code, '') AS technician_code,
               COALESCE(s.code, '') AS standard_code, cert.next_due_on
        FROM certificates cert
        JOIN calibration_jobs j ON j.id = cert.job_id
        JOIN instruments i ON i.id = j.instrument_id
        JOIN customers c ON c.id = i.customer_id
        LEFT JOIN technicians t ON t.id = j.technician_id
        LEFT JOIN reference_standards s ON s.id = j.standard_id
        WHERE cert.issued_on >= ? AND cert.issued_on <= ?
          AND (? IS NULL OR cert.result = ?)
        ORDER BY cert.issued_on DESC, cert.number DESC
        """,
        (start.isoformat(), end.isoformat(), result, result),
    )


class InvoiceRegisterEntry(NamedTuple):
    number: str
    status: str
    issued_on: date | None
    customer_code: str
    lines: int
    jobs: int
    total_cents: int
    age_days: int | None


def invoice_register(
    store: Store, *, as_of: date, status: str | None = None
) -> list[InvoiceRegisterEntry]:
    """Every invoice with its customer, line count and total.

    Drafts have no issue date or age; issued invoices show their age
    at ``as_of`` so a receivables review can sort by it. ``status``
    optionally filters to draft, issued, paid or void.
    """
    validate_choice(status, field="status", choices=("draft", "issued", "paid", "void"))
    return list_records(
        store,
        InvoiceRegisterEntry,
        """
        SELECT i.number, i.status, i.issued_on, c.code AS customer_code,
               COUNT(l.id) AS lines,
               COUNT(DISTINCT l.job_id) AS jobs,
               COALESCE(SUM(l.amount_cents), 0) AS total_cents,
               CASE WHEN i.issued_on IS NULL THEN NULL
                    ELSE CAST(julianday(?) - julianday(i.issued_on) AS INTEGER)
               END AS age_days
        FROM invoices i
        JOIN customers c ON c.id = i.customer_id
        LEFT JOIN invoice_lines l ON l.invoice_id = i.id
        WHERE (? IS NULL OR i.status = ?)
        GROUP BY i.id, i.number, i.status, i.issued_on, c.code
        ORDER BY CASE WHEN i.issued_on IS NULL THEN '' ELSE i.issued_on END DESC,
                 i.number DESC
        """,
        (as_of.isoformat(), status, status),
    )
