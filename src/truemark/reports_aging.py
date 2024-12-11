"""Aging reports: outstanding invoices and open nonconformances by age."""

from datetime import date
from typing import NamedTuple

from truemark.records import list_records
from truemark.reports_common import invoice_balance_sql
from truemark.store import Store


class InvoiceAging(NamedTuple):
    bucket: str
    invoices: int
    outstanding_cents: int


def invoice_aging(store: Store, *, as_of: date) -> list[InvoiceAging]:
    """Outstanding issued invoices bucketed by age at ``as_of``.

    Buckets are always returned in age order, including empty ones, so
    a receivables review sees the whole shape: current (up to 30 days),
    31-60, 61-90 and over 90 days. Outstanding is the balance after
    payments and credit notes, not the invoice total. Paid, draft and
    void invoices are excluded.
    """
    found = list_records(
        store,
        InvoiceAging,
        f"""
        SELECT CASE
                   WHEN julianday(?) - julianday(i.issued_on) > 90 THEN 'over_90'
                   WHEN julianday(?) - julianday(i.issued_on) > 60 THEN '61_90'
                   WHEN julianday(?) - julianday(i.issued_on) > 30 THEN '31_60'
                   ELSE 'current'
               END AS bucket,
               COUNT(*) AS invoices,
               COALESCE(SUM({invoice_balance_sql("i")}), 0) AS outstanding_cents
        FROM invoices i
        WHERE i.status = 'issued' AND i.issued_on IS NOT NULL
        GROUP BY bucket
        """,
        (as_of.isoformat(), as_of.isoformat(), as_of.isoformat()),
    )
    by_bucket = {entry.bucket: entry for entry in found}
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
    return list_records(
        store,
        NonconformanceAging,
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
