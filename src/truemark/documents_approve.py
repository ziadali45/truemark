"""Revision approval, withdrawal and review-due reporting.

Approval is by someone other than the revision author. Approving
supersedes the previously approved revision in the same
transaction, so exactly one revision is current at any time.
The next review date is the effective date plus the document's
review interval in calendar months.
"""


from truemark import records
from truemark.dates import add_months, parse_date
from truemark.documents import (
    _REV_COLUMNS,
    ControlledDocument,
    DocumentRevision,
    get_document,
    get_revision,
)
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store


def approve_revision(
    store: Store, *, actor: str, revision_id: int, approved_on: str, effective_on: str | None = None
) -> DocumentRevision:
    approved = parse_date("approved_on", approved_on)
    effective = parse_date("effective_on", effective_on) if effective_on else approved
    if effective < approved:
        raise ValidationError("effective_on is before approved_on")
    with store.mutation(actor) as actor:
        revision = get_revision(store, revision_id)
        records.require_status("revision", str(revision.revision), revision.status, "draft")
        if actor == revision.author:
            raise BlockedError("revision approval must be by someone other than the author")
        document = get_document(store, revision.document_id)
        if document.status != "active":
            raise BlockedError(f"document {document.code} is obsolete")
        store.execute(
            "UPDATE document_revisions SET status = 'superseded'"
            " WHERE document_id = ? AND status = 'approved'",
            (revision.document_id,),
        )
        records.update_fields(
            store,
            "document_revisions",
            revision_id,
            {
                "status": "approved",
                "approved_by": actor,
                "approved_on": approved.isoformat(),
                "effective_on": effective.isoformat(),
                "next_review_on": add_months(
                    effective, document.review_interval_months
                ).isoformat(),
            },
        )
        records.audit_change(
            store,
            actor,
            "document.approve",
            "document",
            revision.document_id,
            f"{document.code} rev {revision.revision}",
        )
    return get_revision(store, revision_id)


def withdraw_revision(store: Store, *, actor: str, revision_id: int) -> DocumentRevision:
    with store.mutation(actor) as actor:
        revision = get_revision(store, revision_id)
        if revision.status in ("superseded", "withdrawn"):
            raise BlockedError(f"revision {revision.revision} is already {revision.status}")
        records.update_fields(store, "document_revisions", revision_id, {"status": "withdrawn"})
        records.audit_change(
            store,
            actor,
            "document.withdraw",
            "document",
            revision.document_id,
            f"rev {revision.revision}",
        )
    return get_revision(store, revision_id)


def mark_obsolete(store: Store, *, actor: str, document_id: int) -> ControlledDocument:
    with store.mutation(actor) as actor:
        document = get_document(store, document_id)
        records.require_status("document", document.code, document.status, "active")
        records.update_fields(store, "controlled_documents", document_id, {"status": "obsolete"})
        store.execute(
            "UPDATE document_revisions SET status = 'withdrawn'"
            " WHERE document_id = ? AND status IN ('draft', 'approved')",
            (document_id,),
        )
        records.audit_change(
            store, actor, "document.obsolete", "document", document_id, document.code
        )
    return get_document(store, document_id)


def current_revision(store: Store, document_id: int) -> DocumentRevision | None:
    get_document(store, document_id)
    rows = records.list_records(
        store,
        DocumentRevision,
        f"SELECT {_REV_COLUMNS} FROM document_revisions"
        " WHERE document_id = ? AND status = 'approved'",
        (document_id,),
    )
    return rows[0] if rows else None


def list_revisions(store: Store, document_id: int) -> list[DocumentRevision]:
    get_document(store, document_id)
    return records.list_records(
        store,
        DocumentRevision,
        f"SELECT {_REV_COLUMNS} FROM document_revisions WHERE document_id = ? ORDER BY revision",
        (document_id,),
    )
