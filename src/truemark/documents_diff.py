"""Section-level diff between two revisions of one document.

Reviewers sign changes, not documents. The diff joins
sections on their stable key and classifies each as added,
removed, changed or unchanged, with word-count movement
so a one-line tolerance edit and a rewritten method do
not look alike in the approval queue. Title-only changes
count as changed: retitling a clause changes what staff
believe it governs, even when the body stands still.
"""

from typing import NamedTuple

from truemark.document_sections import RevisionSection, list_sections
from truemark.documents import get_revision
from truemark.errors import BlockedError
from truemark.store import Store


class SectionDiff(NamedTuple):
    section_key: str
    change: str
    old_title: str
    new_title: str
    old_words: int
    new_words: int
    word_delta: int


class RevisionDiff(NamedTuple):
    document_id: int
    from_revision: int
    to_revision: int
    added: int
    removed: int
    changed: int
    unchanged: int
    word_delta: int
    rows: tuple[SectionDiff, ...]


def _classify(old: RevisionSection | None, new: RevisionSection | None) -> str:
    if old is None:
        return "added"
    if new is None:
        return "removed"
    if old.title != new.title or old.body != new.body:
        return "changed"
    return "unchanged"


def diff_revisions(store: Store, from_revision_id: int, to_revision_id: int) -> RevisionDiff:
    """Diff two revisions of the same document, section by section."""
    source = get_revision(store, from_revision_id)
    target = get_revision(store, to_revision_id)
    if source.document_id != target.document_id:
        raise BlockedError("revisions belong to different documents")
    before = {row.section_key: row for row in list_sections(store, from_revision_id)}
    after = {row.section_key: row for row in list_sections(store, to_revision_id)}
    ordered_keys = [row.section_key for row in list_sections(store, to_revision_id)]
    ordered_keys += [key for key in before if key not in after]
    rows: list[SectionDiff] = []
    for key in ordered_keys:
        old, new = before.get(key), after.get(key)
        old_words = old.word_count if old else 0
        new_words = new.word_count if new else 0
        rows.append(
            SectionDiff(
                section_key=key,
                change=_classify(old, new),
                old_title=old.title if old else "",
                new_title=new.title if new else "",
                old_words=old_words,
                new_words=new_words,
                word_delta=new_words - old_words,
            )
        )
    names = ("added", "removed", "changed", "unchanged")
    added, removed, changed, unchanged = (
        sum(1 for row in rows if row.change == name) for name in names
    )
    identity = (source.document_id, source.revision, target.revision)
    totals = (added, removed, changed, unchanged, sum(row.word_delta for row in rows))
    return RevisionDiff(*identity, *totals, tuple(rows))


def diff_rows(store: Store, from_revision_id: int, to_revision_id: int) -> list[SectionDiff]:
    """Only the moving sections, for the approval queue table."""
    diff = diff_revisions(store, from_revision_id, to_revision_id)
    return [row for row in diff.rows if row.change != "unchanged"]


def diff_summary(store: Store, from_revision_id: int, to_revision_id: int) -> RevisionDiff:
    """Section change totals between two revisions, without the rows."""
    return diff_revisions(store, from_revision_id, to_revision_id)._replace(rows=())
