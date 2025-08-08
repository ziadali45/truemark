"""Completion gate: submitted jobs need an approved, still-valid review."""

from datetime import date

import pytest

from helpers import make_point
from test_data_reviews import awaiting_job
from truemark.data_review_decide import approve_review, reject_review
from truemark.data_reviews import submit_review
from truemark.errors import BlockedError
from truemark.jobs import get_job
from truemark.jobs_lifecycle import transition_job
from truemark.measurements import list_points, record_reading
from truemark.specs import JobStatus
from truemark.store import Store


def _complete(store: Store, job_id: int) -> str:
    done = transition_job(
        store, actor="alice", job_id=job_id, target=JobStatus.COMPLETED, on=date(2026, 12, 12)
    )
    return done.status.value


def _submit(store: Store, job_id: int, on: str = "2026-12-10") -> int:
    return submit_review(store, actor="alice", job_id=job_id, reviewer="bob", on=on).id


def test_job_never_submitted_completes_as_before(store: Store) -> None:
    assert _complete(store, awaiting_job(store)) == "completed"


def test_pending_review_blocks_completion(store: Store) -> None:
    job_id = awaiting_job(store)
    _submit(store, job_id)
    with pytest.raises(BlockedError, match="data review 1 is pending"):
        _complete(store, job_id)
    assert get_job(store, job_id).status is JobStatus.AWAITING_REVIEW


def test_approved_review_allows_completion(store: Store) -> None:
    job_id = awaiting_job(store)
    approve_review(store, actor="bob", review_id=_submit(store, job_id), on="2026-12-11")
    assert _complete(store, job_id) == "completed"


def test_rejected_then_resubmitted_and_approved(store: Store) -> None:
    job_id = awaiting_job(store)
    reject_review(
        store, actor="bob", review_id=_submit(store, job_id), on="2026-12-11", reason="recheck P1"
    )
    transition_job(store, actor="alice", job_id=job_id, target=JobStatus.AWAITING_REVIEW)
    with pytest.raises(BlockedError, match="is rejected"):
        _complete(store, job_id)
    approve_review(
        store, actor="bob", review_id=_submit(store, job_id, on="2026-12-11"), on="2026-12-12"
    )
    assert _complete(store, job_id) == "completed"


def test_readings_changed_after_approval_reopen_gate(store: Store) -> None:
    job_id = awaiting_job(store)
    approve_review(store, actor="bob", review_id=_submit(store, job_id), on="2026-12-11")
    point = list_points(store, job_id)[0]
    # A new unmeasured, zero-uncertainty point after approval must
    # reopen the gate even though the approval itself still stands.
    make_point(store, job_id, label="P2", nominal="20", uncertainty="0")
    record_reading(store, actor="alice", point_id=point.id, phase="as_left", value="10.2")
    with pytest.raises(BlockedError, match="no longer passes its checklist"):
        _complete(store, job_id)
