"""Deciding a data review: approve, reject, or request changes.

Approval is the only decision that leaves the job where it is
(awaiting_review, now cleared to complete). Rejection and a request
for changes both send the job back to in_progress with the reason
on the review row, so the technician sees exactly what to fix and
the resubmission starts a fresh review rather than editing history.
Only the named reviewer may decide, and never on a date before the
data reached them.
"""

from datetime import date

from truemark.data_review_checklist import review_checklist
from truemark.data_reviews import DataReview, get_review
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError
from truemark.jobs_lifecycle import transition_job
from truemark.records import audit_change, update_fields
from truemark.specs import JobStatus
from truemark.store import Store
from truemark.validation import optional_text, require_text


def approve_review(
    store: Store, *, actor: str, review_id: int, on: str, note: str | None = None
) -> DataReview:
    """Approve only when the computed checklist passes on the day."""
    decided_on = parse_date("on", on)
    with store.mutation(actor) as actor:
        review = _pending_for(store, review_id, actor)
        _require_decision_day(review, decided_on)
        checklist = review_checklist(store, review_id, on=decided_on)
        if not checklist.ready:
            raise BlockedError(f"review {review_id} cannot be approved: {checklist.problems}")
        _record(store, actor, review, "approved", decided_on, optional_text("note", note))
    return get_review(store, review_id)


def reject_review(store: Store, *, actor: str, review_id: int, on: str, reason: str) -> DataReview:
    """Reject the data outright; the job returns to in_progress."""
    return _send_back(
        store, actor=actor, review_id=review_id, on=on, reason=reason, status="rejected"
    )


def request_changes(
    store: Store, *, actor: str, review_id: int, on: str, reason: str
) -> DataReview:
    """Ask for corrections; same return path, softer verdict."""
    return _send_back(
        store, actor=actor, review_id=review_id, on=on, reason=reason, status="changes_requested"
    )


def _send_back(
    store: Store, *, actor: str, review_id: int, on: str, reason: str, status: str
) -> DataReview:
    decided_on = parse_date("on", on)
    reason = require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        review = _pending_for(store, review_id, actor)
        _require_decision_day(review, decided_on)
        _record(store, actor, review, status, decided_on, reason)
        transition_job(store, actor=actor, job_id=review.job_id, target=JobStatus.IN_PROGRESS)
    return get_review(store, review_id)


def _pending_for(store: Store, review_id: int, actor: str) -> DataReview:
    review = get_review(store, review_id)
    if review.status != "pending":
        raise InvalidTransitionError(f"review {review_id} is already {review.status}")
    if actor != review.reviewer:
        raise ConflictError(
            f"review {review_id} is assigned to {review.reviewer}; {actor} cannot decide it"
        )
    return review


def _require_decision_day(review: DataReview, decided_on: date) -> None:
    if decided_on < review.submitted_on:
        raise ConflictError(f"decision date {decided_on} precedes submission {review.submitted_on}")


def _record(
    store: Store, actor: str, review: DataReview, status: str, decided_on: date, note: str
) -> None:
    update_fields(
        store,
        "job_data_reviews",
        review.id,
        {
            "status": status,
            "decided_by": actor,
            "decided_on": decided_on.isoformat(),
            "decision_note": note,
        },
    )
    audit_change(
        store,
        actor,
        f"data_review.{status}",
        "job",
        review.job_id,
        f"review {review.id}: {note}" if note else f"review {review.id}",
    )
