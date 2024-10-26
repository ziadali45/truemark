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
    assert row is not None  # aggregate query always returns one row
    certificates = int(row["certificates_issued"])
    passed = int(row["certificates_pass"])
    return LabSummary(
        customers=int(row["customers"]),
        active_instruments=int(row["active_instruments"]),
        overdue_instruments=int(row["overdue_instruments"]),
        open_jobs=int(row["open_jobs"]),
        completed_jobs=int(row["completed_jobs"]),
        open_nonconformances=int(row["open_nonconformances"]),
        certificates_issued=certificates,
        outstanding_cents=int(row["outstanding_cents"]),
        paid_cents=int(row["paid_cents"]),
        average_turnaround_days=(
            float(row["average_turnaround_days"])
            if row["average_turnaround_days"] is not None
            else None
        ),
        fastest_turnaround_days=(
            int(row["fastest_turnaround_days"])
            if row["fastest_turnaround_days"] is not None
            else None
        ),
        slowest_turnaround_days=(
            int(row["slowest_turnaround_days"])
            if row["slowest_turnaround_days"] is not None
            else None
        ),
        certificates_pass=passed,
        certificates_fail=int(row["certificates_fail"]),
        certificates_indeterminate=int(row["certificates_indeterminate"]),
        pass_rate_percent=(100.0 * passed / certificates) if certificates else None,
    )
