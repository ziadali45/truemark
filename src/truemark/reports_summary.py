"""Laboratory summary: headline counts and money totals computed in SQL."""

from datetime import date
from typing import NamedTuple

from truemark.errors import DatabaseError
from truemark.records import row_int as _count
from truemark.reports_common import (
    invoice_balance_sql,
    invoice_collected_sql,
    optional_float,
    optional_int,
    pass_rate,
)
from truemark.store import Store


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
        f"""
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
          (SELECT COALESCE(SUM({invoice_balance_sql("i")}), 0) FROM invoices i
            WHERE i.status = 'issued')
              AS outstanding_cents,
          (SELECT COALESCE(SUM({invoice_collected_sql("i")}), 0) FROM invoices i
            WHERE i.status IN ('issued', 'paid'))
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
        average_turnaround_days=optional_float(row["average_turnaround_days"]),
        fastest_turnaround_days=optional_int(row["fastest_turnaround_days"]),
        slowest_turnaround_days=optional_int(row["slowest_turnaround_days"]),
        certificates_pass=passed,
        certificates_fail=_count(row, "certificates_fail"),
        certificates_indeterminate=_count(row, "certificates_indeterminate"),
        pass_rate_percent=pass_rate(passed, certificates),
    )
