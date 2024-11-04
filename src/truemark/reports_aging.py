"""Aging reports: outstanding invoices and open nonconformances by age."""

from datetime import date
from typing import NamedTuple

from truemark.records import row_day as _day
from truemark.records import row_int as _count
from truemark.records import row_text as _text
from truemark.store import Store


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
