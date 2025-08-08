"""Approving, rejecting and sending data back for corrections."""

import pytest

from test_data_reviews import awaiting_job
from truemark.data_review_decide import approve_review, reject_review, request_changes
from truemark.data_review_findings import add_finding, list_findings, resolve_finding
from truemark.data_reviews import submit_review
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError
from truemark.jobs import get_job
from truemark.specs import JobStatus
from truemark.store import Store


def _pending(store: Store, code: str = "JOB-1", *, measured: bool = True) -> tuple[int, int]:
    job_id = awaiting_job(store, code=code, measured=measured)
    review = submit_review(store, actor="alice", job_id=job_id, reviewer="bob", on="2026-12-10")
    return job_id, review.id


def _approve(store: Store, review_id: int, on: str = "2026-12-11", actor: str = "bob") -> str:
    return approve_review(store, actor=actor, review_id=review_id, on=on).status


def _finding(
    store: Store,
    review_id: int,
    severity: str = "minor",
    actor: str = "bob",
    on: str = "2026-12-11",
    category: str = "documentation",
) -> int:
    return add_finding(
        store,
        actor=actor,
        review_id=review_id,
        category=category,
        severity=severity,
        detail=f"{category} needs attention",
        on=on,
    ).id


def test_approve_keeps_job_awaiting_and_stamps_decision(store: Store) -> None:
    job_id, review_id = _pending(store)
    decided = approve_review(store, actor="bob", review_id=review_id, on="2026-12-12", note="ok")
    assert (decided.status, decided.decided_by, decided.decision_note) == ("approved", "bob", "ok")
    assert decided.turnaround_days() == 2
    assert get_job(store, job_id).status is JobStatus.AWAITING_REVIEW
    with pytest.raises(InvalidTransitionError, match="already approved"):
        _approve(store, review_id, on="2026-12-13")


def test_only_named_reviewer_decides_and_not_before_submission(store: Store) -> None:
    _job, review_id = _pending(store)
    with pytest.raises(ConflictError, match="assigned to bob"):
        _approve(store, review_id, actor="alice")
    with pytest.raises(ConflictError, match="precedes submission"):
        _approve(store, review_id, on="2026-12-09")


def test_approval_refused_while_checklist_fails(store: Store) -> None:
    _job, review_id = _pending(store, measured=False)
    with pytest.raises(BlockedError, match="lack readings"):
        _approve(store, review_id)


def test_reject_and_changes_send_job_back_with_reason(store: Store) -> None:
    job_id, review_id = _pending(store)
    rejected = reject_review(
        store, actor="bob", review_id=review_id, on="2026-12-11", reason="as-left copied"
    )
    assert (rejected.status, rejected.decision_note) == ("rejected", "as-left copied")
    assert get_job(store, job_id).status is JobStatus.IN_PROGRESS
    job2, review2 = _pending(store, code="JOB-2")
    changed = request_changes(
        store, actor="bob", review_id=review2, on="2026-12-11", reason="add units note"
    )
    assert changed.status == "changes_requested"
    assert get_job(store, job2).status is JobStatus.IN_PROGRESS
    with pytest.raises(InvalidTransitionError, match="already changes_requested"):
        reject_review(store, actor="bob", review_id=review2, on="2026-12-12", reason="late")


def test_major_finding_blocks_until_submitter_resolves(store: Store) -> None:
    _job, review_id = _pending(store)
    finding_id = _finding(store, review_id, severity="major", category="uncertainty")
    assert [row.id for row in list_findings(store, review_id)] == [finding_id]
    with pytest.raises(BlockedError, match="major review finding"):
        _approve(store, review_id)
    with pytest.raises(ConflictError, match="cannot resolve"):
        resolve_finding(
            store, actor="bob", finding_id=finding_id, resolution="done", on="2026-12-11"
        )
    resolved = resolve_finding(
        store, actor="alice", finding_id=finding_id, resolution="budget attached", on="2026-12-12"
    )
    assert not resolved.open and resolved.resolved_by == "alice"
    with pytest.raises(ConflictError, match="already resolved"):
        resolve_finding(
            store, actor="alice", finding_id=finding_id, resolution="again", on="2026-12-12"
        )
    assert _approve(store, review_id, on="2026-12-12") == "approved"


def test_finding_guards(store: Store) -> None:
    _job, review_id = _pending(store)
    with pytest.raises(ConflictError, match="belongs to bob"):
        _finding(store, review_id, actor="alice", category="points")
    with pytest.raises(ConflictError, match="precedes submission"):
        _finding(store, review_id, on="2026-12-09", category="points")
    minor_id = _finding(store, review_id)
    with pytest.raises(ConflictError, match="precedes raised_on"):
        resolve_finding(
            store, actor="alice", finding_id=minor_id, resolution="early", on="2026-12-10"
        )
    assert _approve(store, review_id) == "approved"
    with pytest.raises(InvalidTransitionError, match="findings are frozen"):
        resolve_finding(
            store, actor="alice", finding_id=minor_id, resolution="tidied", on="2026-12-12"
        )
    with pytest.raises(InvalidTransitionError, match="findings frozen"):
        _finding(store, review_id, on="2026-12-12", category="other")
