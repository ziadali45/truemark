"""Second-person review of calibration data before completion.

The technician who produced the readings submits the job, naming a
different person as reviewer; that separation is the whole point of
the check, so the schema and this module both refuse self-review.
A job may be resubmitted after a rejection or a request for
changes, and each attempt is its own row: the history of who looked
at what, and what they decided, is never overwritten. Only the
latest review governs completion (see the gate in jobs_lifecycle).
Jobs that were never submitted keep the pre-existing completion
path, so introducing reviews does not strand work already in flight.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ConflictError, InvalidTransitionError
from truemark.jobs import get_job
from truemark.records import (
    audit_change,
    from_row,
    get_record,
    insert_fields,
    list_filtered,
    validate_status,
)
from truemark.specs import JobStatus
from truemark.store import Store
from truemark.validation import optional_text, require_actor

REVIEW_STATUSES = ("pending", "approved", "rejected", "changes_requested")
DECIDED_STATUSES = REVIEW_STATUSES[1:]


class DataReview(NamedTuple):
    """One submission of a job's data to a named second person."""

    id: int
    job_id: int
    submitted_by: str
    submitted_on: date
    reviewer: str
    status: str
    decided_by: str
    decided_on: date | None
    note: str
    decision_note: str

    @property
    def decided(self) -> bool:
        return self.status in DECIDED_STATUSES

    def turnaround_days(self) -> int | None:
        """Calendar days from submission to decision, once decided."""
        if self.decided_on is None:
            return None
        return (self.decided_on - self.submitted_on).days


_COLUMNS = (
    "id, job_id, submitted_by, submitted_on, reviewer, status, "
    "decided_by, decided_on, note, decision_note"
)


def submit_review(
    store: Store,
    *,
    actor: str,
    job_id: int,
    reviewer: str,
    on: str,
    note: str | None = None,
) -> DataReview:
    """Hand an awaiting-review job to a named reviewer.

    Refuses jobs in any other state (the readings are either still
    being taken or already frozen), a reviewer who is the submitter,
    a second pending review for the same job, and a submission date
    before the job was even received.
    """
    reviewer = require_actor(reviewer)
    submitted_on = parse_date("on", on)
    with store.mutation(actor) as actor:
        if reviewer == actor:
            raise ConflictError(
                f"reviewer {reviewer} submitted the data; a second person must check it"
            )
        job = get_job(store, job_id)
        if job.status is not JobStatus.AWAITING_REVIEW:
            raise InvalidTransitionError(
                f"job {job.code} is {job.status.value}; only awaiting_review jobs "
                "can be submitted for data review"
            )
        if submitted_on < job.received_on:
            raise ConflictError(
                f"submitted_on {submitted_on} is before job {job.code} "
                f"received_on {job.received_on}"
            )
        pending = latest_review(store, job_id)
        if pending is not None and pending.status == "pending":
            raise ConflictError(
                f"job {job.code} already has pending review {pending.id} with {pending.reviewer}"
            )
        review_id = insert_fields(
            store,
            "job_data_reviews",
            {
                "job_id": job_id,
                "submitted_by": actor,
                "submitted_on": submitted_on.isoformat(),
                "reviewer": reviewer,
                "note": optional_text("note", note),
            },
        )
        audit_change(store, actor, "data_review.submit", "job", job_id, f"{job.code} -> {reviewer}")
    return get_review(store, review_id)


def get_review(store: Store, review_id: int) -> DataReview:
    return get_record(store, DataReview, "job_data_reviews", _COLUMNS, review_id, "data review")


def latest_review(store: Store, job_id: int) -> DataReview | None:
    """The most recent submission for a job, or None if never submitted."""
    row = store.query_one(
        f"SELECT {_COLUMNS} FROM job_data_reviews WHERE job_id = ? ORDER BY id DESC LIMIT 1",
        (job_id,),
    )
    return from_row(DataReview, row) if row is not None else None


def list_reviews(
    store: Store,
    *,
    status: str | None = None,
    reviewer: str | None = None,
    job_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[DataReview]:
    """Reviews newest first, optionally narrowed by status/reviewer/job."""
    validate_status("data review", status, REVIEW_STATUSES)
    return list_filtered(
        store,
        DataReview,
        "job_data_reviews",
        _COLUMNS,
        [("job_id", job_id), ("reviewer", reviewer), ("status", status)],
        "submitted_on DESC, id DESC",
        page=(limit, offset),
    )
