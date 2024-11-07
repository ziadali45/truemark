"""Operational reports facade.

The implementations live in the ``reports_*`` modules, split at real
seams (summary, revenue, people, aging, forecast, registers); this
module re-exports their public names so existing callers keep one
import site.
"""

from datetime import date
from typing import NamedTuple

from truemark.records import row_int as _count
from truemark.records import row_optional_day
from truemark.records import row_text as _text
from truemark.reports_aging import (
    InvoiceAging,
    NonconformanceAging,
    invoice_aging,
    nonconformance_aging,
)
from truemark.reports_common import optional_int as _optional_int
from truemark.reports_common import validate_choice as _validate_choice
from truemark.reports_forecast import (
    DueForecast,
    PromisedForecast,
    due_forecast,
    promised_forecast,
)
from truemark.reports_people import (
    CustomerActivity,
    TechnicianPerformance,
    customer_activity,
    technician_performance,
)
from truemark.reports_registers import (
    CertificateRegisterEntry,
    InstrumentHistoryEntry,
    JobTimelineEntry,
    StandardUsage,
    certificate_register,
    instrument_history,
    job_timeline,
    standard_usage,
)
from truemark.reports_revenue import (
    CustomerRevenue,
    PeriodRevenue,
    revenue_by_customer,
    revenue_by_period,
)
from truemark.reports_summary import LabSummary, lab_summary
from truemark.store import Store

__all__ = [
    "CertificateRegisterEntry",
    "CustomerActivity",
    "CustomerRevenue",
    "DueForecast",
    "InstrumentHistoryEntry",
    "InvoiceAging",
    "JobTimelineEntry",
    "LabSummary",
    "NonconformanceAging",
    "PeriodRevenue",
    "PromisedForecast",
    "StandardUsage",
    "TechnicianPerformance",
    "certificate_register",
    "customer_activity",
    "due_forecast",
    "instrument_history",
    "invoice_aging",
    "job_timeline",
    "lab_summary",
    "nonconformance_aging",
    "promised_forecast",
    "revenue_by_customer",
    "revenue_by_period",
    "standard_usage",
    "technician_performance",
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
