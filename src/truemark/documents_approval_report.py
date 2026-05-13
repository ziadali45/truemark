"""Approval-chain depth: workload, cycle time and rejection.

Chains make review sequential, which makes the queue
legible: pending steps name their assignee, overdue steps
name whose diary slipped, and completed chains measure
how long a revision actually spent in review. Rejection
rate is reported beside cycle time because a fast chain
that rejects everything is not a healthy chain — it is
authors learning the standard at the approver's desk.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.records import list_records
from truemark.store import Store


class AssigneeWorkload(NamedTuple):
    assignee: str
    pending: int
    overdue: int
    next_due_on: date
    oldest_due_on: date


def approval_workload(store: Store, *, as_of: str) -> list[AssigneeWorkload]:
    """Pending chain steps per assignee, most overdue first.

    Only the current step of each chain can be decided,
    but every pending step is committed diary time, so
    the workload counts all of them: a reviewer named
    third on five chains is loaded before any of those
    chains reaches them, and rescheduling should see it.
    """
    day = parse_date("as_of", as_of).isoformat()
    sql = (
        "SELECT assignee, COUNT(*) AS pending,"
        " SUM(due_on < ?) AS overdue, MIN(due_on) AS oldest_due_on,"
        " MIN(CASE WHEN due_on >= ? THEN due_on END) AS next_due_on"
        " FROM document_approval_steps WHERE status = 'pending'"
        " GROUP BY assignee ORDER BY overdue DESC, pending DESC, assignee"
    )
    rows = list_records(store, AssigneeWorkload, sql, (day, day))
    return [row._replace(next_due_on=row.next_due_on or row.oldest_due_on) for row in rows]


class ApprovalSummary(NamedTuple):
    as_of: date
    open_chains: int
    approved_chains: int
    rejected_chains: int
    pending_steps: int
    overdue_steps: int
    rejection_pct: int
    avg_cycle_days: int


def approval_summary(store: Store, *, as_of: str) -> ApprovalSummary:
    """Chain totals with rejection share and mean cycle days.

    Cycle time runs from chain start to completion over
    decided chains only; open chains would flatter the
    average while they are still waiting, which is the
    opposite of what the quality review needs to see.
    """
    day = parse_date("as_of", as_of)
    chain_sql = (
        "SELECT status, COUNT(*) AS total,"
        " AVG(julianday(completed_on) - julianday(started_on)) AS cycle"
        " FROM document_approval_chains GROUP BY status"
    )
    totals: dict[str, int] = {}
    cycles: list[float] = []
    for row in store.query_all(chain_sql):
        totals[str(row["status"])] = int(row["total"])
        if row["status"] in ("approved", "rejected") and row["cycle"] is not None:
            cycles.extend([float(row["cycle"])] * int(row["total"]))
    step_sql = (
        "SELECT COUNT(*) AS pending, SUM(due_on < ?) AS overdue"
        " FROM document_approval_steps WHERE status = 'pending'"
    )
    step_row = store.query_one(step_sql, (day.isoformat(),))
    decided = totals.get("approved", 0) + totals.get("rejected", 0)
    rejection = (100 * totals.get("rejected", 0) // decided) if decided else 0
    chain_counts = (totals.get("open", 0), totals.get("approved", 0), totals.get("rejected", 0))
    pending = int(step_row["pending"]) if step_row else 0
    overdue = int(step_row["overdue"] or 0) if step_row else 0
    cycle_days = int(sum(cycles) / len(cycles)) if cycles else 0
    return ApprovalSummary(day, *chain_counts, pending, overdue, rejection, cycle_days)


class StepAging(NamedTuple):
    bucket: str
    steps: int


def approval_aging(store: Store, *, as_of: str) -> list[StepAging]:
    """Pending steps bucketed by days past due, current first."""
    day = parse_date("as_of", as_of)
    bucket_names = ("current", "1-7 days", "8-30 days", "over 30 days")
    buckets = [(name, 0) for name in bucket_names]
    sql = "SELECT due_on FROM document_approval_steps WHERE status = 'pending'"
    for row in store.query_all(sql):
        late = (day - date.fromisoformat(str(row["due_on"]))).days
        index = 0 if late <= 0 else 1 if late <= 7 else 2 if late <= 30 else 3
        buckets[index] = (buckets[index][0], buckets[index][1] + 1)
    return [StepAging(bucket=name, steps=count) for name, count in buckets]
