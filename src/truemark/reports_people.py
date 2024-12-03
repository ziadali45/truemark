"""People reports: technician performance and customer activity."""

from datetime import date
from typing import NamedTuple

from truemark.records import list_records
from truemark.store import Store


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
    return list_records(
        store,
        TechnicianPerformance,
        """
        SELECT t.id AS technician_id, t.code,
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
                   AS certificates_indeterminate,
               CASE WHEN COUNT(DISTINCT cert.id) = 0 THEN NULL
                    ELSE 100.0
                         * COUNT(DISTINCT CASE WHEN cert.result = 'pass'
                                               THEN cert.id END)
                         / COUNT(DISTINCT cert.id)
               END AS pass_rate_percent
        FROM technicians t
        LEFT JOIN calibration_jobs j ON j.technician_id = t.id
        LEFT JOIN certificates cert ON cert.job_id = j.id
        GROUP BY t.id, t.code
        ORDER BY completed_jobs DESC, t.code
        """,
    )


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
    return list_records(
        store,
        CustomerActivity,
        """
        SELECT c.id AS customer_id, c.code, c.active,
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
