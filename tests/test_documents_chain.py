"""Document approval chains: routing, sequential sign-off, rejection."""

import pytest

from truemark.documents import add_revision, create_document
from truemark.documents_approve import approve_revision, list_revisions
from truemark.documents_chain import (
    cancel_chain,
    chain_steps,
    decide_step,
    list_chains,
    reschedule_effective,
    start_chain,
)
from truemark.documents_report import overdue_approvals
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError, ValidationError
from truemark.store import Store

STEPS = [
    ("reviewer", "rev-a", "2026-02-05"),
    ("reviewer", "rev-b", "2026-02-10"),
    ("approver", "quality-manager", "2026-02-15"),
]


def _revision(store: Store, *, approve_first: bool = False) -> int:
    document = create_document(
        store,
        actor="alice",
        code="SOP-CHAIN",
        title="Chain SOP",
        kind="procedure",
        owner="quality-manager",
        created_on="2026-01-15",
    )
    first = add_revision(
        store, actor="author-a", document_id=document.id, summary="v1", created_on="2026-01-20"
    )
    if not approve_first:
        return first.id
    approve_revision(store, actor="quality-manager", revision_id=first.id, approved_on="2026-01-25")
    second = add_revision(
        store, actor="author-a", document_id=document.id, summary="v2", created_on="2026-02-01"
    )
    return second.id


def test_chain_signoff_approves_and_supersedes(store: Store) -> None:
    revision_id = _revision(store, approve_first=True)
    chain = start_chain(
        store,
        actor="alice",
        revision_id=revision_id,
        steps=STEPS,
        started_on="2026-02-01",
        scheduled_effective_on="2026-03-01",
    )
    steps = chain_steps(store, chain.id)
    assert [step.status for step in steps] == ["pending"] * 3
    with pytest.raises(BlockedError, match="earlier chain steps"):
        decide_step(
            store, actor="rev-b", step_id=steps[1].id, decision="approve", decided_on="2026-02-03"
        )
    with pytest.raises(BlockedError, match="assigned to rev-a"):
        decide_step(
            store, actor="rev-b", step_id=steps[0].id, decision="approve", decided_on="2026-02-03"
        )
    decide_step(
        store, actor="rev-a", step_id=steps[0].id, decision="approve", decided_on="2026-02-04"
    )
    decide_step(
        store, actor="rev-b", step_id=steps[1].id, decision="approve", decided_on="2026-02-09"
    )
    final = decide_step(
        store,
        actor="quality-manager",
        step_id=steps[2].id,
        decision="approve",
        decided_on="2026-02-14",
        comment="Approved for use",
    )
    assert final.status == "approved"
    assert list_chains(store, revision_id)[0].status == "approved"
    revisions = list_revisions(store, 1)
    assert [r.status for r in revisions] == ["superseded", "approved"]
    assert revisions[1].effective_on is not None
    assert revisions[1].effective_on.isoformat() == "2026-03-01"
    assert revisions[1].approved_by == "quality-manager"


def test_rejection_returns_revision_and_allows_restart(store: Store) -> None:
    revision_id = _revision(store)
    chain = start_chain(
        store, actor="alice", revision_id=revision_id, steps=STEPS, started_on="2026-02-01"
    )
    steps = chain_steps(store, chain.id)
    with pytest.raises(ValidationError, match="comment"):
        decide_step(
            store, actor="rev-a", step_id=steps[0].id, decision="reject", decided_on="2026-02-03"
        )
    rejected = decide_step(
        store,
        actor="rev-a",
        step_id=steps[0].id,
        decision="reject",
        decided_on="2026-02-03",
        comment="Temperature limits missing",
    )
    assert rejected.comment == "Temperature limits missing"
    assert [s.status for s in chain_steps(store, chain.id)] == ["rejected", "skipped", "skipped"]
    assert list_revisions(store, 1)[0].status == "draft"
    restarted = start_chain(
        store,
        actor="alice",
        revision_id=revision_id,
        steps=[("approver", "quality-manager", "2026-02-20")],
        started_on="2026-02-06",
        scheduled_effective_on="2026-02-10",
    )
    step = chain_steps(store, restarted.id)[0]
    decide_step(
        store,
        actor="quality-manager",
        step_id=step.id,
        decision="approve",
        decided_on="2026-02-12",
    )
    revision = list_revisions(store, 1)[0]
    assert revision.status == "approved"
    # Late sign-off slips the scheduled effective date to approval day.
    assert revision.effective_on is not None and revision.effective_on.isoformat() == "2026-02-12"


def test_chain_validation_and_open_chain_conflict(store: Store) -> None:
    revision_id = _revision(store)
    bad_step_sets = [
        [],
        [("reviewer", "rev-a", "2026-02-05")],
        [("approver", "author-a", "2026-02-05")],
        [("reviewer", "rev-a", "2026-02-05"), ("approver", "rev-a", "2026-02-06")],
        [("reviewer", "rev-a", "2026-02-10"), ("approver", "qm", "2026-02-05")],
        [("approver", "qm", "2026-01-01")],
    ]
    for steps in bad_step_sets:
        with pytest.raises((BlockedError, ValidationError)):
            start_chain(
                store, actor="alice", revision_id=revision_id, steps=steps, started_on="2026-02-01"
            )
    start_chain(store, actor="alice", revision_id=revision_id, steps=STEPS, started_on="2026-02-01")
    with pytest.raises(ConflictError, match="open chain"):
        start_chain(
            store, actor="alice", revision_id=revision_id, steps=STEPS, started_on="2026-02-02"
        )


def test_overdue_cancel_and_reschedule(store: Store) -> None:
    revision_id = _revision(store)
    chain = start_chain(
        store, actor="alice", revision_id=revision_id, steps=STEPS, started_on="2026-02-01"
    )
    overdue = overdue_approvals(store, as_of="2026-02-08")
    assert [(row.assignee, row.days_overdue) for row in overdue] == [("rev-a", 3)]
    moved = reschedule_effective(store, actor="alice", chain_id=chain.id, effective_on="2026-04-01")
    assert moved.scheduled_effective_on is not None
    assert moved.scheduled_effective_on.isoformat() == "2026-04-01"
    cancelled = cancel_chain(store, actor="alice", chain_id=chain.id, cancelled_on="2026-02-09")
    assert cancelled.status == "cancelled"
    assert [s.status for s in chain_steps(store, chain.id)] == ["skipped"] * 3
    assert overdue_approvals(store, as_of="2026-03-01") == []
    with pytest.raises(InvalidTransitionError, match="not open"):
        cancel_chain(store, actor="alice", chain_id=chain.id, cancelled_on="2026-02-10")
