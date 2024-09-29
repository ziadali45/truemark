"""Operational summary: counts and money totals computed in SQL."""

from dataclasses import dataclass
from datetime import date

from truemark.store import Store


@dataclass(frozen=True)
class LabSummary:
    customers: int
    active_instruments: int
    overdue_instruments: int
    open_jobs: int
    completed_jobs: int
    open_nonconformances: int
    certificates_issued: int
    outstanding_cents: int
    paid_cents: int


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
              AS paid_cents
        """,
        (as_of.isoformat(),),
    )
    assert row is not None  # aggregate query always returns one row
    return LabSummary(
        customers=int(row["customers"]),
        active_instruments=int(row["active_instruments"]),
        overdue_instruments=int(row["overdue_instruments"]),
        open_jobs=int(row["open_jobs"]),
        completed_jobs=int(row["completed_jobs"]),
        open_nonconformances=int(row["open_nonconformances"]),
        certificates_issued=int(row["certificates_issued"]),
        outstanding_cents=int(row["outstanding_cents"]),
        paid_cents=int(row["paid_cents"]),
    )
