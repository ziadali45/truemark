"""Operational summary: counts and money totals computed in SQL."""

import sqlite3
from datetime import date
from typing import NamedTuple

from truemark.errors import DatabaseError, ValidationError
from truemark.records import row_day as _day
from truemark.records import row_int as _count
from truemark.records import row_optional_day
from truemark.records import row_text as _text
from truemark.store import Store


def _optional_float(value: float | int | str | None) -> float | None:
    return float(value) if value is not None else None


def _optional_int(value: float | int | str | None) -> int | None:
    return int(value) if value is not None else None


def _validate_choice(value: str | None, *, field: str, choices: tuple[str, ...]) -> None:
    if value is not None and value not in choices:
        raise ValidationError(f"{field} must be {', '.join(choices)}, got {value!r}")


def _validate_horizon(value: int, *, unit: str, maximum: int) -> None:
    if isinstance(value, bool) or not 1 <= value <= maximum:
        raise ValidationError(f"{unit} must be between 1 and {maximum}, got {value!r}")


def _pass_rate(passed: int, total: int) -> float | None:
    """Pass percentage, or ``None`` when nothing was certified yet."""
    return (100.0 * passed / total) if total else None


class LabSummary(NamedTuple):
    customers: int
    active_instruments: int
    overdue_instruments: int
    open_jobs: int
    completed_jobs: int
    open_nonconformances: int
    certificates_issued: int
    outstanding_cents: int
    paid_cents: int
    average_turnaround_days: float | None
    fastest_turnaround_days: int | None
    slowest_turnaround_days: int | None
    certificates_pass: int
    certificates_fail: int
    certificates_indeterminate: int
    pass_rate_percent: float | None


def lab_summary(store: Store, *, as_of: date) -> LabSummary:
    row = store.query_one(
        """
        SELECT
          (SELECT COUNT(*) FROM customers WHERE active = 1) AS customers,
          (SELECT COUNT(*) FROM instruments WHERE status = 'active')
              AS active_instruments,
          (SELECT COUNT(*) FROM instruments
            WHERE status = 'active' AND next_due_on IS NOT NULL AND next_due_on < ?)
              AS overdue_instruments,
          (SELECT COUNT(*) FROM calibration_jobs
            WHERE status NOT IN ('completed', 'cancelled')) AS open_jobs,
          (SELECT COUNT(*) FROM calibration_jobs WHERE status = 'completed')
              AS completed_jobs,
          (SELECT COUNT(*) FROM nonconformances WHERE status = 'open')
              AS open_nonconformances,
          (SELECT COUNT(*) FROM certificates) AS certificates_issued,
          (SELECT COALESCE(SUM(l.amount_cents), 0) FROM invoice_lines l
            JOIN invoices i ON i.id = l.invoice_id WHERE i.status = 'issued')
              AS outstanding_cents,
          (SELECT COALESCE(SUM(l.amount_cents), 0) FROM invoice_lines l
            JOIN invoices i ON i.id = l.invoice_id WHERE i.status = 'paid')
              AS paid_cents,
          (SELECT AVG(julianday(completed_on) - julianday(received_on))
             FROM calibration_jobs
            WHERE status = 'completed' AND completed_on IS NOT NULL)
              AS average_turnaround_days,
          (SELECT MIN(CAST(julianday(completed_on) - julianday(received_on) AS INTEGER))
             FROM calibration_jobs
            WHERE status = 'completed' AND completed_on IS NOT NULL)
              AS fastest_turnaround_days,
          (SELECT MAX(CAST(julianday(completed_on) - julianday(received_on) AS INTEGER))
             FROM calibration_jobs
            WHERE status = 'completed' AND completed_on IS NOT NULL)
              AS slowest_turnaround_days,
          (SELECT COUNT(*) FROM certificates WHERE result = 'pass')
              AS certificates_pass,
          (SELECT COUNT(*) FROM certificates WHERE result = 'fail')
              AS certificates_fail,
          (SELECT COUNT(*) FROM certificates WHERE result = 'indeterminate')
              AS certificates_indeterminate
        """,
        (as_of.isoformat(),),
    )
    if row is None:  # aggregate query should always return one row
        raise DatabaseError("lab summary query returned no row")
    certificates = _count(row, "certificates_issued")
    passed = _count(row, "certificates_pass")
    return LabSummary(
        customers=_count(row, "customers"),
        active_instruments=_count(row, "active_instruments"),
        overdue_instruments=_count(row, "overdue_instruments"),
        open_jobs=_count(row, "open_jobs"),
        completed_jobs=_count(row, "completed_jobs"),
        open_nonconformances=_count(row, "open_nonconformances"),
        certificates_issued=certificates,
        outstanding_cents=_count(row, "outstanding_cents"),
        paid_cents=_count(row, "paid_cents"),
        average_turnaround_days=_optional_float(row["average_turnaround_days"]),
        fastest_turnaround_days=_optional_int(row["fastest_turnaround_days"]),
        slowest_turnaround_days=_optional_int(row["slowest_turnaround_days"]),
        certificates_pass=passed,
        certificates_fail=_count(row, "certificates_fail"),
        certificates_indeterminate=_count(row, "certificates_indeterminate"),
        pass_rate_percent=_pass_rate(passed, certificates),
    )


class CustomerRevenue(NamedTuple):
    customer_id: int
    customer_code: str
    invoices: int
    revenue_cents: int
    outstanding_cents: int
    paid_cents: int


class PeriodRevenue(NamedTuple):
    period: str
    invoices: int
    revenue_cents: int
    outstanding_cents: int
    paid_cents: int


def _validate_range(start: date, end: date) -> None:
    if end < start:
        raise ValidationError(f"end {end} is before start {start}")


_REVENUE_AGGREGATES = """
               COUNT(DISTINCT i.id) AS invoices,
               COALESCE(SUM(l.amount_cents), 0) AS revenue_cents,
               COALESCE(SUM(CASE WHEN i.status = 'issued'
                                 THEN l.amount_cents ELSE 0 END), 0)
                   AS outstanding_cents,
               COALESCE(SUM(CASE WHEN i.status = 'paid'
                                 THEN l.amount_cents ELSE 0 END), 0)
                   AS paid_cents
"""


def _revenue_rows(store: Store, start: date, end: date, *, by_customer: bool) -> list[sqlite3.Row]:
    _validate_range(start, end)
    if by_customer:
        select = "c.id AS customer_id, c.code AS customer_code,"
        join = "JOIN customers c ON c.id = i.customer_id"
        group_order = "GROUP BY c.id, c.code ORDER BY revenue_cents DESC, c.code"
    else:
        select = "substr(i.issued_on, 1, 7) AS period,"
        join = ""
        group_order = "GROUP BY period ORDER BY period"
    return list(
        store.query_all(
            f"""
        SELECT {select} {_REVENUE_AGGREGATES}
        FROM invoices i
        {join}
        JOIN invoice_lines l ON l.invoice_id = i.id
        WHERE i.status IN ('issued', 'paid')
          AND i.issued_on >= ? AND i.issued_on <= ?
        {group_order}
        """,
            (start.isoformat(), end.isoformat()),
        )
    )


def _revenue_amounts(row: sqlite3.Row) -> dict[str, int]:
    return {
        "invoices": _count(row, "invoices"),
        "revenue_cents": _count(row, "revenue_cents"),
        "outstanding_cents": _count(row, "outstanding_cents"),
        "paid_cents": _count(row, "paid_cents"),
    }


def revenue_by_customer(store: Store, *, start: date, end: date) -> list[CustomerRevenue]:
    """Recognised revenue per customer for invoices issued in range.

    Draft and void invoices are not revenue; issued invoices are
    outstanding and paid invoices are collected. Largest first.
    """
    rows = _revenue_rows(store, start, end, by_customer=True)
    return [
        CustomerRevenue(
            customer_id=_count(row, "customer_id"),
            customer_code=_text(row, "customer_code"),
            **_revenue_amounts(row),
        )
        for row in rows
    ]


def revenue_by_period(store: Store, *, start: date, end: date) -> list[PeriodRevenue]:
    """Recognised revenue per calendar month (``YYYY-MM``) in range."""
    rows = _revenue_rows(store, start, end, by_customer=False)
    return [PeriodRevenue(period=_text(row, "period"), **_revenue_amounts(row)) for row in rows]


class TechnicianPerformance(NamedTuple):
    technician_id: int
    code: str
    completed_jobs: int
    average_turnaround_days: float | None
    certificates_pass: int
    certificates_fail: int
    certificates_indeterminate: int
    pass_rate_percent: float | None


def technician_performance(store: Store) -> list[TechnicianPerformance]:
    """Completed work, turnaround and certificate outcomes per technician.

    Technicians with no completed jobs are included with zero counts and
    no rates, so a new technician is visible rather than missing.
    Most completed first, then by code. One aggregate query.
    """
    rows = store.query_all(
        """
        SELECT t.id, t.code,
               COUNT(DISTINCT CASE WHEN j.status = 'completed' THEN j.id END)
                   AS completed_jobs,
               AVG(CASE WHEN j.status = 'completed' AND j.completed_on IS NOT NULL
                        THEN julianday(j.completed_on) - julianday(j.received_on) END)
                   AS average_turnaround_days,
               COUNT(DISTINCT CASE WHEN cert.result = 'pass' THEN cert.id END)
                   AS certificates_pass,
               COUNT(DISTINCT CASE WHEN cert.result = 'fail' THEN cert.id END)
                   AS certificates_fail,
               COUNT(DISTINCT CASE WHEN cert.result = 'indeterminate' THEN cert.id END)
                   AS certificates_indeterminate
        FROM technicians t
        LEFT JOIN calibration_jobs j ON j.technician_id = t.id
        LEFT JOIN certificates cert ON cert.job_id = j.id
        GROUP BY t.id, t.code
        ORDER BY completed_jobs DESC, t.code
        """
    )
    result: list[TechnicianPerformance] = []
    for row in rows:
        passed = _count(row, "certificates_pass")
        total = (
            passed + _count(row, "certificates_fail") + _count(row, "certificates_indeterminate")
        )
        result.append(
            TechnicianPerformance(
                technician_id=_count(row, "id"),
                code=_text(row, "code"),
                completed_jobs=_count(row, "completed_jobs"),
                average_turnaround_days=_optional_float(row["average_turnaround_days"]),
                certificates_pass=passed,
                certificates_fail=_count(row, "certificates_fail"),
                certificates_indeterminate=_count(row, "certificates_indeterminate"),
                pass_rate_percent=_pass_rate(passed, total),
            )
        )
    return result


class CustomerActivity(NamedTuple):
    customer_id: int
    code: str
    active: bool
    instruments: int
    overdue_instruments: int
    open_jobs: int
    completed_jobs: int
    certificates: int
    outstanding_cents: int


def customer_activity(store: Store, *, as_of: date) -> list[CustomerActivity]:
    """Per-customer operational picture in one aggregate query.

    Customers with no instruments or jobs appear with zero counts.
    Ordered by open jobs, then overdue instruments, then code, so the
    customers needing attention surface first.
    """
    rows = store.query_all(
        """
        SELECT c.id, c.code, c.active,
               COUNT(DISTINCT CASE WHEN i.status = 'active' THEN i.id END)
                   AS instruments,
               COUNT(DISTINCT CASE WHEN i.status = 'active'
                                    AND i.next_due_on IS NOT NULL
                                    AND i.next_due_on < ? THEN i.id END)
                   AS overdue_instruments,
               COUNT(DISTINCT CASE WHEN j.status NOT IN ('completed', 'cancelled')
                                   THEN j.id END) AS open_jobs,
               COUNT(DISTINCT CASE WHEN j.status = 'completed' THEN j.id END)
                   AS completed_jobs,
               COUNT(DISTINCT cert.id) AS certificates,
               COALESCE((SELECT SUM(l.amount_cents) FROM invoice_lines l
                          JOIN invoices inv ON inv.id = l.invoice_id
                         WHERE inv.customer_id = c.id AND inv.status = 'issued'), 0)
                   AS outstanding_cents
        FROM customers c
        LEFT JOIN instruments i ON i.customer_id = c.id
        LEFT JOIN calibration_jobs j ON j.instrument_id = i.id
        LEFT JOIN certificates cert ON cert.job_id = j.id
        GROUP BY c.id, c.code, c.active
        ORDER BY open_jobs DESC, overdue_instruments DESC, c.code
        """,
        (as_of.isoformat(),),
    )
    return [
        CustomerActivity(
            customer_id=_count(row, "id"),
            code=_text(row, "code"),
            active=bool(row["active"]),
            instruments=_count(row, "instruments"),
            overdue_instruments=_count(row, "overdue_instruments"),
            open_jobs=_count(row, "open_jobs"),
            completed_jobs=_count(row, "completed_jobs"),
            certificates=_count(row, "certificates"),
            outstanding_cents=_count(row, "outstanding_cents"),
        )
        for row in rows
    ]


class InvoiceAging(NamedTuple):
    bucket: str
    invoices: int
    outstanding_cents: int


def invoice_aging(store: Store, *, as_of: date) -> list[InvoiceAging]:
    """Outstanding issued invoices bucketed by age at ``as_of``.

    Buckets are always returned in age order, including empty ones, so
    a receivables review sees the whole shape: current (up to 30 days),
    31-60, 61-90 and over 90 days. Paid, draft and void invoices are
    excluded.
    """
    rows = store.query_all(
        """
        SELECT CASE
                   WHEN julianday(?) - julianday(i.issued_on) > 90 THEN 'over_90'
                   WHEN julianday(?) - julianday(i.issued_on) > 60 THEN '61_90'
                   WHEN julianday(?) - julianday(i.issued_on) > 30 THEN '31_60'
                   ELSE 'current'
               END AS bucket,
               COUNT(DISTINCT i.id) AS invoices,
               COALESCE(SUM(l.amount_cents), 0) AS outstanding_cents
        FROM invoices i
        JOIN invoice_lines l ON l.invoice_id = i.id
        WHERE i.status = 'issued' AND i.issued_on IS NOT NULL
        GROUP BY bucket
        """,
        (as_of.isoformat(), as_of.isoformat(), as_of.isoformat()),
    )
    by_bucket = {
        _text(row, "bucket"): InvoiceAging(
            bucket=_text(row, "bucket"),
            invoices=_count(row, "invoices"),
            outstanding_cents=_count(row, "outstanding_cents"),
        )
        for row in rows
    }
    return [
        by_bucket.get(bucket, InvoiceAging(bucket=bucket, invoices=0, outstanding_cents=0))
        for bucket in ("current", "31_60", "61_90", "over_90")
    ]


class NonconformanceAging(NamedTuple):
    code: str
    job_code: str
    severity: str
    opened_on: date
    age_days: int
    level: str


def nonconformance_aging(store: Store, *, as_of: date) -> list[NonconformanceAging]:
    """Open nonconformances by age, oldest first, with an escalation level.

    Levels: ``watch`` up to a week, ``stale`` up to a month, ``overdue``
    beyond that. Closed nonconformances never appear.
    """
    rows = store.query_all(
        """
        SELECT nc.code, j.code AS job_code, nc.severity, nc.opened_on,
               CAST(julianday(?) - julianday(nc.opened_on) AS INTEGER) AS age_days,
               CASE
                   WHEN julianday(?) - julianday(nc.opened_on) > 30 THEN 'overdue'
                   WHEN julianday(?) - julianday(nc.opened_on) > 7 THEN 'stale'
                   ELSE 'watch'
               END AS level
        FROM nonconformances nc
        JOIN calibration_jobs j ON j.id = nc.job_id
        WHERE nc.status = 'open'
        ORDER BY age_days DESC, nc.code
        """,
        (as_of.isoformat(), as_of.isoformat(), as_of.isoformat()),
    )
    return [
        NonconformanceAging(
            code=_text(row, "code"),
            job_code=_text(row, "job_code"),
            severity=_text(row, "severity"),
            opened_on=_day(row, "opened_on"),
            age_days=_count(row, "age_days"),
            level=_text(row, "level"),
        )
        for row in rows
    ]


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
    rows = store.query_all(
        """
        SELECT s.id, s.code, s.active, s.expires_on,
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
        """
    )
    return [
        StandardUsage(
            standard_id=_count(row, "id"),
            code=_text(row, "code"),
            active=bool(row["active"]),
            expires_on=_day(row, "expires_on"),
            jobs=_count(row, "jobs"),
            open_jobs=_count(row, "open_jobs"),
            completed_jobs=_count(row, "completed_jobs"),
            certificates=_count(row, "certificates"),
            last_used_on=row_optional_day(row, "last_used_on"),
        )
        for row in rows
    ]


class DueForecast(NamedTuple):
    period: str
    instruments: int
    customers: int
    overdue: int


def due_forecast(store: Store, *, as_of: date, months: int = 12) -> list[DueForecast]:
    """Instruments coming due per calendar month from ``as_of``.

    The first period is ``overdue`` for instruments already past due at
    ``as_of``; following periods are ``YYYY-MM`` for the next ``months``
    calendar months. Months with nothing due are omitted, retired
    instruments never appear, and instruments with no due date cannot
    be forecast. ``months`` must be between 1 and 36.
    """
    _validate_horizon(months, unit="months", maximum=36)
    rows = store.query_all(
        """
        SELECT CASE WHEN i.next_due_on < ? THEN 'overdue'
                    ELSE substr(i.next_due_on, 1, 7) END AS period,
               COUNT(*) AS instruments,
               COUNT(DISTINCT i.customer_id) AS customers,
               SUM(CASE WHEN i.next_due_on < ? THEN 1 ELSE 0 END) AS overdue
        FROM instruments i
        WHERE i.status = 'active' AND i.next_due_on IS NOT NULL
          AND i.next_due_on < date(?, 'start of month', ?)
        GROUP BY period
        ORDER BY CASE WHEN period = 'overdue' THEN '' ELSE period END
        """,
        (
            as_of.isoformat(),
            as_of.isoformat(),
            as_of.isoformat(),
            f"+{months} months",
        ),
    )
    return [
        DueForecast(
            period=_text(row, "period"),
            instruments=_count(row, "instruments"),
            customers=_count(row, "customers"),
            overdue=_count(row, "overdue"),
        )
        for row in rows
    ]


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
    from truemark.instruments import get_instrument

    get_instrument(store, instrument_id)
    rows = store.query_all(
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
    return [
        InstrumentHistoryEntry(
            job_code=_text(row, "job_code"),
            status=_text(row, "status"),
            received_on=_day(row, "received_on"),
            promised_on=row_optional_day(row, "promised_on"),
            completed_on=row_optional_day(row, "completed_on"),
            technician_code=_text(row, "technician_code"),
            standard_code=_text(row, "standard_code"),
            certificate_number=_text(row, "certificate_number"),
            certificate_result=_text(row, "certificate_result"),
            price_cents=_count(row, "price_cents"),
        )
        for row in rows
    ]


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
    from truemark.jobs import get_job

    get_job(store, job_id)
    rows = store.query_all(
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
    return [
        JobTimelineEntry(
            created_at=_text(row, "created_at"),
            actor=_text(row, "actor"),
            action=_text(row, "action"),
            entity_type=_text(row, "entity_type"),
            detail=_text(row, "detail"),
        )
        for row in rows
    ]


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
    _validate_range(start, end)
    _validate_choice(result, field="result", choices=("pass", "fail", "indeterminate"))
    rows = store.query_all(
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
    return [
        CertificateRegisterEntry(
            number=_text(row, "number"),
            issued_on=_day(row, "issued_on"),
            issued_by=_text(row, "issued_by"),
            result=_text(row, "result"),
            job_code=_text(row, "job_code"),
            instrument_code=_text(row, "instrument_code"),
            customer_code=_text(row, "customer_code"),
            technician_code=_text(row, "technician_code"),
            standard_code=_text(row, "standard_code"),
            next_due_on=_day(row, "next_due_on"),
        )
        for row in rows
    ]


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
    _validate_choice(status, field="status", choices=("draft", "issued", "paid", "void"))
    rows = store.query_all(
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
    return [
        InvoiceRegisterEntry(
            number=_text(row, "number"),
            status=_text(row, "status"),
            issued_on=row_optional_day(row, "issued_on"),
            customer_code=_text(row, "customer_code"),
            lines=_count(row, "lines"),
            jobs=_count(row, "jobs"),
            total_cents=_count(row, "total_cents"),
            age_days=_optional_int(row["age_days"]),
        )
        for row in rows
    ]


class PromisedForecast(NamedTuple):
    period: str
    jobs: int
    customers: int
    technicians: int
    value_cents: int


def promised_forecast(store: Store, *, as_of: date, weeks: int = 8) -> list[PromisedForecast]:
    """Open jobs promised per ISO week from ``as_of``.

    The first period is ``overdue`` for jobs already past their
    promised date; following periods are ``YYYY-Www`` ISO weeks for
    the next ``weeks`` weeks. Unpromised open jobs cannot be forecast
    and are excluded, as are completed and cancelled jobs. ``weeks``
    must be between 1 and 26.
    """
    _validate_horizon(weeks, unit="weeks", maximum=26)
    rows = store.query_all(
        """
        SELECT CASE WHEN j.promised_on < ? THEN 'overdue'
                    ELSE strftime('%Y-W%W', j.promised_on) END AS period,
               COUNT(*) AS jobs,
               COUNT(DISTINCT i.customer_id) AS customers,
               COUNT(DISTINCT j.technician_id) AS technicians,
               COALESCE(SUM(j.price_cents), 0) AS value_cents
        FROM calibration_jobs j
        JOIN instruments i ON i.id = j.instrument_id
        WHERE j.status NOT IN ('completed', 'cancelled')
          AND j.promised_on IS NOT NULL
          AND j.promised_on < date(?, ?)
        GROUP BY period
        ORDER BY CASE WHEN period = 'overdue' THEN '' ELSE period END
        """,
        (as_of.isoformat(), as_of.isoformat(), f"+{weeks * 7} days"),
    )
    return [
        PromisedForecast(
            period=_text(row, "period"),
            jobs=_count(row, "jobs"),
            customers=_count(row, "customers"),
            technicians=_count(row, "technicians"),
            value_cents=_count(row, "value_cents"),
        )
        for row in rows
    ]
