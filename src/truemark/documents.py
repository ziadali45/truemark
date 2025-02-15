"""Controlled documents: revisions, approval and obsolescence.

A document has numbered revisions. Approving a revision supersedes
the previously approved one and sets its next review date from the
document's review interval. Withdrawing the current revision (or
marking the document obsolete) removes it from use while keeping
the history readable — obsolete documents are never deleted.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import require_code, require_positive_int, require_text

KINDS = ("procedure", "work_instruction", "form", "policy", "manual")


class ControlledDocument(NamedTuple):
    id: int
    code: str
    title: str
    kind: str
    owner: str
    review_interval_months: int
    status: str
    created_on: date


class DocumentRevision(NamedTuple):
    id: int
    document_id: int
    revision: int
    summary: str
    author: str
    status: str
    created_on: date
    approved_by: str = ""
    approved_on: date | None = None
    effective_on: date | None = None
    next_review_on: date | None = None


_DOC_COLUMNS = "id, code, title, kind, owner, review_interval_months, status, created_on"
_REV_COLUMNS = (
    "id, document_id, revision, summary, author, status, created_on,"
    " approved_by, approved_on, effective_on, next_review_on"
)


def create_document(
    store: Store,
    *,
    actor: str,
    code: str,
    title: str,
    kind: str,
    owner: str,
    created_on: str,
    review_interval_months: int = 12,
) -> ControlledDocument:
    cleaned_code = require_code("code", code)
    if kind not in KINDS:
        raise ValidationError(f"kind must be one of: {', '.join(KINDS)}")
    interval = require_positive_int("review_interval_months", review_interval_months, maximum=60)
    created = parse_date("created_on", created_on)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "controlled_documents", cleaned_code, "document")
        document_id = store.insert(
            "INSERT INTO controlled_documents (code, title, kind, owner,"
            " review_interval_months, created_on) VALUES (?, ?, ?, ?, ?, ?)",
            (
                cleaned_code,
                require_text("title", title),
                kind,
                require_text("owner", owner, max_length=120),
                interval,
                created.isoformat(),
            ),
        )
        records.audit_created(
            store, actor=actor, entity_type="document", entity_id=document_id, code=cleaned_code
        )
    return get_document(store, document_id)


def get_document(store: Store, document_id: int) -> ControlledDocument:
    return records.get_record(
        store, ControlledDocument, "controlled_documents", _DOC_COLUMNS, document_id, "document"
    )


def list_documents(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[ControlledDocument]:
    records.validate_status("document", status, ("active", "obsolete"))
    return records.list_page(
        store,
        ControlledDocument,
        f"SELECT {_DOC_COLUMNS} FROM controlled_documents"
        " WHERE (? IS NULL OR status = ?) ORDER BY code",
        (status, status),
        limit=limit,
        offset=offset,
    )


def add_revision(
    store: Store, *, actor: str, document_id: int, summary: str, created_on: str
) -> DocumentRevision:
    created = parse_date("created_on", created_on)
    with store.mutation(actor) as actor:
        document = get_document(store, document_id)
        if document.status != "active":
            raise BlockedError(f"document {document.code} is obsolete")
        row = store.query_one(
            "SELECT COALESCE(MAX(revision), 0) AS top FROM document_revisions"
            " WHERE document_id = ?",
            (document_id,),
        )
        next_revision = int(row["top"]) + 1 if row is not None else 1
        revision_id = store.insert(
            "INSERT INTO document_revisions (document_id, revision, summary, author, created_on)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                document_id,
                next_revision,
                require_text("summary", summary, max_length=500),
                actor,
                created.isoformat(),
            ),
        )
        records.audit_change(
            store,
            actor,
            "document.revision",
            "document",
            document_id,
            f"{document.code} rev {next_revision}",
        )
    return get_revision(store, revision_id)


def get_revision(store: Store, revision_id: int) -> DocumentRevision:
    return records.get_record(
        store, DocumentRevision, "document_revisions", _REV_COLUMNS, revision_id, "revision"
    )
