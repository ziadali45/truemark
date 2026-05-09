"""Sections of a controlled document revision.

A revision summary says what changed; sections say where.
Each draft revision carries its own ordered sections —
scope, method, acceptance, records — so the diff between
two revisions names the clauses that moved instead of
leaving reviewers to reread the whole procedure. Sections
freeze with the revision: once approval starts or lands,
the text reviewers signed is the text that stays, and the
next change belongs to the next revision.
"""

from typing import NamedTuple

from truemark import records
from truemark.documents import get_revision
from truemark.errors import BlockedError, ConflictError, NotFoundError
from truemark.store import Store
from truemark.validation import require_code, require_text

_COLUMNS = "id, revision_id, section_key, title, body, position"


class RevisionSection(NamedTuple):
    id: int
    revision_id: int
    section_key: str
    title: str
    body: str
    position: int

    @property
    def word_count(self) -> int:
        return len(self.body.split())


def list_sections(store: Store, revision_id: int) -> list[RevisionSection]:
    """Sections of one revision in reading order."""
    get_revision(store, revision_id)
    sql = f"SELECT {_COLUMNS} FROM document_revision_sections"
    sql += " WHERE revision_id = ? ORDER BY position"
    return records.list_records(store, RevisionSection, sql, (revision_id,))


def _audit_section(store: Store, actor: str, document_id: int, detail: str) -> None:
    records.audit_change(store, actor, "document.section", "document", document_id, detail)


def _require_draft(store: Store, revision_id: int) -> None:
    revision = get_revision(store, revision_id)
    if revision.status != "draft":
        raise BlockedError(
            f"revision {revision.revision} is {revision.status}; sections are frozen"
        )


def add_section(
    store: Store,
    *,
    actor: str,
    revision_id: int,
    section_key: str,
    title: str,
    body: str,
    position: int | None = None,
) -> RevisionSection:
    """Add one section to a draft revision, appended by default.

    Keys are stable across revisions — ``acceptance`` stays
    ``acceptance`` — because the diff joins on the key, and
    renaming a key reads as a deletion plus an addition,
    which is exactly the review signal a rename deserves.
    """
    cleaned_key = require_code("section_key", section_key)
    cleaned_title = require_text("title", title, max_length=200)
    cleaned_body = require_text("body", body, max_length=20000)
    with store.mutation(actor) as actor:
        _require_draft(store, revision_id)
        existing = list_sections(store, revision_id)
        if any(section.section_key == cleaned_key for section in existing):
            raise ConflictError(f"section {cleaned_key} already exists on this revision")
        chosen = position if position is not None else len(existing) + 1
        if chosen < 1 or any(section.position == chosen for section in existing):
            raise ConflictError(f"position {chosen} is taken or invalid on this revision")
        fields = dict(revision_id=revision_id, section_key=cleaned_key, title=cleaned_title)
        fields.update(body=cleaned_body, position=chosen)
        section_id = records.insert_fields(store, "document_revision_sections", fields)
        revision = get_revision(store, revision_id)
        _audit_section(store, actor, revision.document_id, f"rev {revision.revision} {cleaned_key}")
    rows = [row for row in list_sections(store, revision_id) if row.id == section_id]
    return rows[0]


def remove_section(
    store: Store, *, actor: str, revision_id: int, section_key: str
) -> RevisionSection:
    """Remove one section from a draft; the diff shows the loss."""
    with store.mutation(actor) as actor:
        _require_draft(store, revision_id)
        sections = list_sections(store, revision_id)
        matches = [row for row in sections if row.section_key == section_key]
        if not matches:
            raise NotFoundError(f"section {section_key} not found on revision {revision_id}")
        removed = matches[0]
        store.execute("DELETE FROM document_revision_sections WHERE id = ?", (removed.id,))
        revision = get_revision(store, revision_id)
        _audit_section(store, actor, revision.document_id, f"rev{revision.revision} -{section_key}")
    return removed


def copy_sections(
    store: Store, *, actor: str, revision_id: int, from_revision_id: int
) -> list[RevisionSection]:
    """Seed a draft with another revision's sections to edit.

    Copying is explicit, never automatic on revision
    creation: a form that starts blank should not inherit
    clauses nobody chose, and the audit trail should show
    which revision the draft text descended from.
    """
    with store.mutation(actor) as actor:
        _require_draft(store, revision_id)
        target = get_revision(store, revision_id)
        source = get_revision(store, from_revision_id)
        if source.document_id != target.document_id:
            raise BlockedError("sections copy only within the same document")
        if list_sections(store, revision_id):
            raise ConflictError("target revision already has sections")
        for section in list_sections(store, from_revision_id):
            fields = dict(revision_id=revision_id, section_key=section.section_key)
            fields.update(title=section.title, body=section.body, position=section.position)
            records.insert_fields(store, "document_revision_sections", fields)
        detail = f"rev {target.revision} copied from rev {source.revision}"
        _audit_section(store, actor, target.document_id, detail)
    return list_sections(store, revision_id)
