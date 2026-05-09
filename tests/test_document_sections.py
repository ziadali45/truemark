"""Document revision sections: draft-only editing and copying."""

import pytest

from helpers import ACTOR, make_document
from truemark.document_sections import add_section, copy_sections, list_sections, remove_section
from truemark.documents import add_revision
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
