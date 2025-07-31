"""Submitting jobs for second-person data review."""

import pytest

from helpers import make_job, make_point
from truemark.data_reviews import get_review, latest_review, submit_review
from truemark.errors import ConflictError, InvalidTransitionError, NotFoundError
from truemark.jobs_lifecycle import transition_job
from truemark.measurements import record_reading
from truemark.specs import JobStatus
from truemark.store import Store


def awaiting_job(store: Store, code: str = "JOB-1", *, measured: bool = True) -> int:
    job = make_job(store, code=code)
    point = make_point(store, job.id)
    if measured:
        record_reading(store, actor="alice", point_id=point.id, phase="as_found", value="10.9")
        record_reading(store, actor="alice", point_id=point.id, phase="as_left", value="10.1")
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor="alice", job_id=job.id, target=target)
    return job.id


def test_submit_records_second_person_and_note(store: Store) -> None:
    job_id = awaiting_job(store)
    review = submit_review(
        store, actor="alice", job_id=job_id, reviewer="bob", on="2026-12-10", note="ready"
    )
    assert (review.status, review.submitted_by, review.reviewer) == ("pending", "alice", "bob")
    assert review.note == "ready" and not review.decided and review.turnaround_days() is None
    assert get_review(store, review.id) == review
    assert latest_review(store, job_id) == review


def test_submit_refuses_self_review_and_wrong_state(store: Store) -> None:
    job_id = awaiting_job(store)
    with pytest.raises(ConflictError, match="second person"):
        submit_review(store, actor="alice", job_id=job_id, reviewer="alice", on="2026-12-10")
    early = make_job(store, code="JOB-2")
    with pytest.raises(InvalidTransitionError, match="awaiting_review"):
        submit_review(store, actor="alice", job_id=early.id, reviewer="bob", on="2026-12-10")
    assert latest_review(store, early.id) is None


def test_submit_refuses_duplicate_pending_and_early_date(store: Store) -> None:
    job_id = awaiting_job(store)
    with pytest.raises(ConflictError, match="before job"):
        submit_review(store, actor="alice", job_id=job_id, reviewer="bob", on="2026-11-30")
    submit_review(store, actor="alice", job_id=job_id, reviewer="bob", on="2026-12-10")
    with pytest.raises(ConflictError, match="already has pending"):
        submit_review(store, actor="alice", job_id=job_id, reviewer="carol", on="2026-12-11")


def test_unknown_review_is_refused(store: Store) -> None:
    with pytest.raises(NotFoundError, match="data review not found"):
        get_review(store, 99)
