"""Customer SLA breach forecasting from queue and turnaround history.

``sla.breach_forecast`` ranks open jobs by days left to promise.
This module projects when each open job will actually finish: the
customer's own turnaround history (median and p90 of completed
jobs in the last 180 days, falling back to the laboratory-wide
history, then to a stated default) combined with the job's place
in the open queue and the laboratory's recent throughput. A job
whose median projection lands after its promise is critical; one
only the p90 projection misses is on watch. Snapshots freeze a
forecast so its accuracy can be judged once the jobs complete.
"""

import math
from datetime import date, timedelta
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.store import Store

HISTORY_DAYS = 180
THROUGHPUT_DAYS = 90
MIN_HISTORY_JOBS = 3
DEFAULT_MEDIAN_DAYS = 10
DEFAULT_P90_DAYS = 15
RISK_ORDER = {"breached": 0, "critical": 1, "watch": 2, "comfortable": 3, "unpromised": 4}
OPEN_STATUSES = ("received", "scheduled", "in_progress", "on_hold", "awaiting_review")


class TurnaroundBasis(NamedTuple):
    customer_code: str
    completed_jobs: int
    median_days: int
    p90_days: int
    basis: str  # customer, lab or default


class JobProjection(NamedTuple):
    job_id: int
    job_code: str
    customer_code: str
    status: str
    received_on: date
    promised_on: date | None
    queue_position: int
    expected_days: int
    projected_on: date
    projected_p90_on: date
    projected_late_days: int
    risk: str


def _percentile(sorted_days: list[int], fraction: float) -> int:
    """Nearest-rank percentile of a non-empty sorted sample."""
    rank = max(1, math.ceil(fraction * len(sorted_days)))
    return sorted_days[rank - 1]


def _turnaround_history(store: Store, day: date) -> dict[str, list[int]]:
    """Completed turnaround days per customer inside the window."""
    since = (day - timedelta(days=HISTORY_DAYS)).isoformat()
    rows = store.query_all(
        "SELECT c.code AS customer_code,"
        " CAST(julianday(j.completed_on) - julianday(j.received_on) AS INTEGER) AS days"
        " FROM calibration_jobs j"
        " JOIN instruments i ON i.id = j.instrument_id"
        " JOIN customers c ON c.id = i.customer_id"
        " WHERE j.status = 'completed' AND j.completed_on BETWEEN ? AND ?",
        (since, day.isoformat()),
    )
    history: dict[str, list[int]] = {}
    for row in rows:
        history.setdefault(str(row["customer_code"]), []).append(max(0, int(row["days"])))
    return history


def _basis_for(customer_code: str, history: dict[str, list[int]]) -> TurnaroundBasis:
    own = sorted(history.get(customer_code, []))
    if len(own) >= MIN_HISTORY_JOBS:
        return TurnaroundBasis(
            customer_code, len(own), _percentile(own, 0.5), _percentile(own, 0.9), "customer"
        )
    lab = sorted(days for sample in history.values() for days in sample)
    if len(lab) >= MIN_HISTORY_JOBS:
        return TurnaroundBasis(
            customer_code, len(lab), _percentile(lab, 0.5), _percentile(lab, 0.9), "lab"
        )
    return TurnaroundBasis(customer_code, 0, DEFAULT_MEDIAN_DAYS, DEFAULT_P90_DAYS, "default")


def turnaround_basis(store: Store, *, customer_code: str, as_of: str) -> TurnaroundBasis:
    """The history a customer's projections are built on."""
    return _basis_for(customer_code, _turnaround_history(store, parse_date("as_of", as_of)))


def _throughput_per_day(store: Store, day: date) -> float:
    """Completions per day over the throughput window, floored."""
    since = (day - timedelta(days=THROUGHPUT_DAYS)).isoformat()
    row = store.query_one(
        "SELECT COUNT(*) AS done FROM calibration_jobs"
        " WHERE status = 'completed' AND completed_on BETWEEN ? AND ?",
        (since, day.isoformat()),
    )
    done = int(row["done"]) if row is not None else 0
    return max(done / THROUGHPUT_DAYS, 1.0)


def _risk(day: date, promised: date | None, projected: date, projected_p90: date) -> str:
    if promised is None:
        return "unpromised"
    if promised < day:
        return "breached"
    if projected > promised:
        return "critical"
    if projected_p90 > promised or (promised - projected).days <= 2:
        return "watch"
    return "comfortable"
