"""Document revision sections: draft-only editing and copying."""

import pytest

from helpers import ACTOR, make_document
from truemark.document_sections import add_section, copy_sections, list_sections, remove_section
from truemark.documents import add_revision
from truemark.documents_approval_report import approval_aging, approval_summary, approval_workload
from truemark.documents_chain import chain_steps, decide_step, start_chain
from truemark.documents_diff import diff_revisions, diff_rows
from truemark.errors import BlockedError, ConflictError
from truemark.store import Store


def _draft(store: Store, document_id: int, summary: str = "first") -> int:
    revision = add_revision(
        store, actor=ACTOR, document_id=document_id, summary=summary, created_on="2026-02-01"
    )
    return revision.id


def _add(store: Store, revision_id: int, key: str, body: str = "text here") -> None:
    add_section(store, actor=ACTOR, revision_id=revision_id, section_key=key, title=key, body=body)


def test_sections_order_and_conflicts(store: Store) -> None:
    document = make_document(store)
    revision_id = _draft(store, document.id)
    _add(store, revision_id, "scope", "covers calipers")
    _add(store, revision_id, "method", "three readings each point")
    rows = list_sections(store, revision_id)
    assert [(row.section_key, row.position, row.word_count) for row in rows] == [
        ("scope", 1, 2),
        ("method", 2, 4),
    ]
    with pytest.raises(ConflictError, match="already exists"):
        _add(store, revision_id, "scope")
    removed = remove_section(store, actor=ACTOR, revision_id=revision_id, section_key="method")
    assert removed.title == "method"
    assert [row.section_key for row in list_sections(store, revision_id)] == ["scope"]


def test_copy_sections_into_next_draft(store: Store) -> None:
    document = make_document(store)
    first = _draft(store, document.id)
    _add(store, first, "scope")
    second = _draft(store, document.id, summary="second")
    copied = copy_sections(store, actor=ACTOR, revision_id=second, from_revision_id=first)
    assert [row.section_key for row in copied] == ["scope"]
    with pytest.raises(ConflictError, match="already has sections"):
        copy_sections(store, actor=ACTOR, revision_id=second, from_revision_id=first)
    other = make_document(store, code="SOP-TOR-01", title="Torque SOP")
    foreign = _draft(store, other.id)
    with pytest.raises(BlockedError, match="same document"):
        copy_sections(store, actor=ACTOR, revision_id=foreign, from_revision_id=first)


def test_diff_classifies_section_changes(store: Store) -> None:
    document = make_document(store)
    first = _draft(store, document.id)
    _add(store, first, "scope", "covers calipers only")
    _add(store, first, "method", "three readings")
    _add(store, first, "records", "keep five years")
    second = _draft(store, document.id, summary="second")
    copy_sections(store, actor=ACTOR, revision_id=second, from_revision_id=first)
    remove_section(store, actor=ACTOR, revision_id=second, section_key="records")
    _add(store, second, "acceptance", "within tolerance")
    diff = diff_revisions(store, first, second)
    assert (diff.added, diff.removed, diff.changed, diff.unchanged) == (1, 1, 0, 2)
    assert diff.word_delta == -1
    assert [row.change for row in diff_rows(store, first, second)] == ["added", "removed"]
    other = make_document(store, code="SOP-TOR-01", title="Torque SOP")
    with pytest.raises(BlockedError, match="different documents"):
        diff_revisions(store, first, _draft(store, other.id))


def test_approval_workload_summary_and_aging(store: Store) -> None:
    document = make_document(store)
    revision_id = _draft(store, document.id)
    steps = [("reviewer", "rev-a", "2026-02-05"), ("approver", "qm", "2026-02-20")]
    chain = start_chain(
        store, actor=ACTOR, revision_id=revision_id, steps=steps, started_on="2026-02-01"
    )
    workload = approval_workload(store, as_of="2026-02-10")
    assert workload[0].assignee == "rev-a" and workload[0].overdue == 1
    assert workload[1].assignee == "qm" and workload[1].pending == 1
    aging = approval_aging(store, as_of="2026-02-10")
    assert [(row.bucket, row.steps) for row in aging if row.steps] == [
        ("current", 1),
        ("1-7 days", 1),
    ]
    first_step = chain_steps(store, chain.id)[0]
    rejection = dict(actor="rev-a", step_id=first_step.id, decision="reject")
    decide_step(store, decided_on="2026-02-11", comment="tolerance clause unclear", **rejection)
    summary = approval_summary(store, as_of="2026-02-12")
    assert (summary.rejected_chains, summary.rejection_pct) == (1, 100)
    assert summary.avg_cycle_days == 10 and summary.pending_steps == 0
