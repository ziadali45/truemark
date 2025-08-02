"""Queue, workload and outcome reporting for data reviews.

The queue answers "what is waiting, and for how long"; workload
answers "who is carrying it"; stats answer "does the second-person
check actually catch anything" through the approval rate and how
long decisions take. Ages are computed against a caller-supplied
day so reports are reproducible in tests and audits alike.
"""

from datetime import date
from statistics import median
from typing import NamedTuple

from truemark.data_reviews import REVIEW_STATUSES, DataReview
from truemark.dates import parse_date
from truemark.records import list_records
from truemark.store import Store

_COLUMNS = (
    "id, job_id, submitted_by, submitted_on, reviewer, status, "
    "decided_by, decided_on, note, decision_note"
)


class QueueEntry(NamedTuple):
    review_id: int
    job_id: int
    job_code: str
    submitted_by: str
    reviewer: str
    submitted_on: date
    age_days: int
    waiting_band: str


class ReviewerWorkload(NamedTuple):
    reviewer: str
    pending: int
    decided: int
    approved: int
    sent_back: int
    avg_turnaround_days: float


class ReviewStats(NamedTuple):
    total: int
    pending: int
    approved: int
    rejected: int
    changes_requested: int
    approval_rate_pct: float
    avg_turnaround_days: float
    median_turnaround_days: float
    oldest_pending_age_days: int


def pending_queue(store: Store, *, as_of: str, reviewer: str | None = None) -> list[QueueEntry]:
    """Pending reviews oldest first, banded fresh/ageing/overdue.

    Bands: up to two days is normal turnaround, three to five is
    ageing, beyond five the reviewer is the bottleneck and the job
    is visibly stuck behind the check rather than the bench work.
    """
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT r.id, r.job_id, j.code AS job_code, r.submitted_by, r.reviewer,"
        " r.submitted_on FROM job_data_reviews r"
        " JOIN calibration_jobs j ON j.id = r.job_id"
        " WHERE r.status = 'pending' AND (? IS NULL OR r.reviewer = ?)"
        " ORDER BY r.submitted_on, r.id",
        (reviewer, reviewer),
    )
    entries = []
    for row in rows:
        submitted = date.fromisoformat(str(row["submitted_on"]))
        age = max((day - submitted).days, 0)
        band = "fresh" if age <= 2 else "ageing" if age <= 5 else "overdue"
        entries.append(
            QueueEntry(
                review_id=int(row["id"]),
                job_id=int(row["job_id"]),
                job_code=str(row["job_code"]),
                submitted_by=str(row["submitted_by"]),
                reviewer=str(row["reviewer"]),
                submitted_on=submitted,
                age_days=age,
                waiting_band=band,
            )
        )
    return entries


def reviewer_workload(store: Store) -> list[ReviewerWorkload]:
    """Per-reviewer load and speed, busiest pending queue first."""
    rows = store.query_all(
        "SELECT reviewer,"
        " SUM(status = 'pending') AS pending,"
        " SUM(status != 'pending') AS decided,"
        " SUM(status = 'approved') AS approved,"
        " SUM(status IN ('rejected', 'changes_requested')) AS sent_back,"
        " AVG(julianday(decided_on) - julianday(submitted_on)) AS avg_days"
        " FROM job_data_reviews GROUP BY reviewer"
        " ORDER BY pending DESC, decided DESC, reviewer"
    )
    return [
        ReviewerWorkload(
            reviewer=str(row["reviewer"]),
            pending=int(row["pending"]),
            decided=int(row["decided"]),
            approved=int(row["approved"]),
            sent_back=int(row["sent_back"]),
            avg_turnaround_days=round(float(row["avg_days"] or 0.0), 2),
        )
        for row in rows
    ]


def review_stats(store: Store, *, as_of: str) -> ReviewStats:
    """Outcome totals with approval rate and decision turnaround."""
    day = parse_date("as_of", as_of)
    reviews = list_records(
        store, DataReview, f"SELECT {_COLUMNS} FROM job_data_reviews ORDER BY id"
    )
    by_status = {status: 0 for status in REVIEW_STATUSES}
    turnarounds = []
    for review in reviews:
        by_status[review.status] += 1
        days = review.turnaround_days()
        if days is not None:
            turnarounds.append(days)
    decided = len(turnarounds)
    queue = pending_queue(store, as_of=day.isoformat())
    return ReviewStats(
        total=len(reviews),
        pending=by_status["pending"],
        approved=by_status["approved"],
        rejected=by_status["rejected"],
        changes_requested=by_status["changes_requested"],
        approval_rate_pct=round(100.0 * by_status["approved"] / decided, 1) if decided else 0.0,
        avg_turnaround_days=round(sum(turnarounds) / decided, 2) if decided else 0.0,
        median_turnaround_days=float(median(turnarounds)) if turnarounds else 0.0,
        oldest_pending_age_days=max((entry.age_days for entry in queue), default=0),
    )
