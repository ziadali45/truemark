"""Document approval chains: routing, sequential sign-off, rejection."""

import pytest

from truemark.documents import add_revision, create_document
from truemark.documents_approve import approve_revision, list_revisions
from truemark.documents_chain import chain_steps, decide_step, list_chains, start_chain
from truemark.errors import BlockedError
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
