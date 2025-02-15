"""Controlled documents: revision approval, supersession, review due."""

import pytest

from helpers import ACTOR
from truemark.documents import add_revision, create_document, list_documents
from truemark.documents_approve import (
    approve_revision,
    current_revision,
    list_revisions,
    mark_obsolete,
    withdraw_revision,
)
from truemark.documents_report import review_due
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store


def _document(store: Store) -> int:
    document = create_document(
        store,
        actor=ACTOR,
        code="SOP-CAL-01",
        title="Caliper SOP",
        kind="procedure",
        owner="quality-manager",
        created_on="2026-01-15",
        review_interval_months=12,
    )
    return document.id


def test_revision_approval_supersedes_previous(store: Store) -> None:
    document_id = _document(store)
    first = add_revision(
        store,
        actor="author-a",
        document_id=document_id,
        summary="Initial issue",
        created_on="2026-01-20",
    )
    approved = approve_revision(
        store, actor="quality-manager", revision_id=first.id, approved_on="2026-02-01"
    )
    assert approved.status == "approved"
    assert approved.next_review_on is not None
    assert approved.next_review_on.isoformat() == "2027-02-01"
    second = add_revision(
        store,
        actor="author-a",
        document_id=document_id,
        summary="Add temperature limits",
        created_on="2026-06-01",
    )
    assert second.revision == 2
    approve_revision(
        store,
        actor="quality-manager",
        revision_id=second.id,
        approved_on="2026-06-10",
        effective_on="2026-07-01",
    )
    revisions = list_revisions(store, document_id)
    assert [r.status for r in revisions] == ["superseded", "approved"]
    current = current_revision(store, document_id)
    assert current is not None and current.revision == 2
    assert current.next_review_on is not None
    assert current.next_review_on.isoformat() == "2027-07-01"


def test_author_cannot_approve_own_revision(store: Store) -> None:
    document_id = _document(store)
    revision = add_revision(
        store, actor="author-a", document_id=document_id, summary="Draft", created_on="2026-01-20"
    )
    with pytest.raises(BlockedError, match="other than the author"):
        approve_revision(store, actor="author-a", revision_id=revision.id, approved_on="2026-02-01")


def test_withdraw_and_obsolete(store: Store) -> None:
    document_id = _document(store)
    revision = add_revision(
        store, actor="author-a", document_id=document_id, summary="Draft", created_on="2026-01-20"
    )
    withdrawn = withdraw_revision(store, actor=ACTOR, revision_id=revision.id)
    assert withdrawn.status == "withdrawn"
    with pytest.raises(BlockedError, match="already withdrawn"):
        withdraw_revision(store, actor=ACTOR, revision_id=revision.id)
    obsolete = mark_obsolete(store, actor=ACTOR, document_id=document_id)
    assert obsolete.status == "obsolete"
    assert [d.code for d in list_documents(store, status="obsolete")] == ["SOP-CAL-01"]
    with pytest.raises(BlockedError, match="obsolete"):
        add_revision(
            store, actor=ACTOR, document_id=document_id, summary="Late", created_on="2026-03-01"
        )


def test_review_due_report(store: Store) -> None:
    document_id = _document(store)
    revision = add_revision(
        store, actor="author-a", document_id=document_id, summary="Initial", created_on="2025-01-20"
    )
    approve_revision(
        store, actor="quality-manager", revision_id=revision.id, approved_on="2025-02-01"
    )
    due = review_due(store, as_of="2026-03-01", within_days=90)
    assert len(due) == 1
    assert due[0].document_code == "SOP-CAL-01"
    assert due[0].overdue is True
    assert due[0].days_until_review == -28
    assert review_due(store, as_of="2025-06-01", within_days=30) == []
    with pytest.raises(ValidationError):
        create_document(
            store,
            actor=ACTOR,
            code="X-1",
            title="t",
            kind="memo",
            owner="qm",
            created_on="2026-01-01",
        )
