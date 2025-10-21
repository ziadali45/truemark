"""Multi-step approval chains for controlled document revisions.

A draft revision is routed through an ordered chain of reviewers
ending in an approver. Sign-off is strictly sequential and only
by the named assignee, never the revision author. Rejection
returns the revision to the author with the reviewer's comment
and skips the remaining steps; a fresh chain may then be started.
Final sign-off approves the revision in the same transaction,
superseding (withdrawing from use) the previous current revision,
effective on the chain's scheduled date or the approval date if
sign-off ran late. The single-approver path in documents_approve
stays available for documents without a chain.
"""

from collections.abc import Sequence
from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.documents import get_document, get_revision
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.validation import require_choice, require_text

ROLES = ("reviewer", "approver")


class ApprovalChain(NamedTuple):
    id: int
    revision_id: int
    status: str
    scheduled_effective_on: date | None
    started_by: str
    started_on: date
    completed_on: date | None


class ApprovalStep(NamedTuple):
    id: int
    chain_id: int
    position: int
    role: str
    assignee: str
    status: str
    due_on: date
    decided_by: str = ""
    decided_on: date | None = None
    comment: str = ""


_CHAIN = "id, revision_id, status, scheduled_effective_on, started_by, started_on, completed_on"
_STEP = "id, chain_id, position, role, assignee, status, due_on, decided_by, decided_on, comment"


def get_chain(store: Store, chain_id: int) -> ApprovalChain:
    table = "document_approval_chains"
    return records.get_record(store, ApprovalChain, table, _CHAIN, chain_id, "approval chain")


def chain_steps(store: Store, chain_id: int) -> list[ApprovalStep]:
    get_chain(store, chain_id)
    sql = f"SELECT {_STEP} FROM document_approval_steps WHERE chain_id = ? ORDER BY position"
    return records.list_records(store, ApprovalStep, sql, (chain_id,))


def list_chains(store: Store, revision_id: int) -> list[ApprovalChain]:
    get_revision(store, revision_id)
    sql = f"SELECT {_CHAIN} FROM document_approval_chains WHERE revision_id = ? ORDER BY id"
    return records.list_records(store, ApprovalChain, sql, (revision_id,))


def _validate_steps(
    steps: Sequence[tuple[str, str, str]], *, author: str, started: date
) -> list[tuple[str, str, date]]:
    if not steps:
        raise ValidationError("an approval chain needs at least one step")
    if len(steps) > 10:
        raise ValidationError(f"an approval chain allows at most 10 steps, got {len(steps)}")
    cleaned: list[tuple[str, str, date]] = []
    previous_due = started
    for role, assignee, due_on in steps:
        require_choice("role", role, ROLES)
        person = require_text("assignee", assignee, max_length=120)
        if person == author:
            raise BlockedError("the revision author cannot sit on its approval chain")
        due = parse_date("due_on", due_on)
        if due < previous_due:
            raise ValidationError("step due dates must not run backwards along the chain")
        previous_due = due
        cleaned.append((role, person, due))
    if cleaned[-1][0] != "approver":
        raise ValidationError("the final chain step must be an approver")
    people = [person for _role, person, _due in cleaned]
    if len(set(people)) != len(people):
        raise ValidationError("each chain step needs a different assignee")
    return cleaned


def start_chain(
    store: Store,
    *,
    actor: str,
    revision_id: int,
    steps: Sequence[tuple[str, str, str]],
    started_on: str,
    scheduled_effective_on: str | None = None,
) -> ApprovalChain:
    started = parse_date("started_on", started_on)
    scheduled = None
    if scheduled_effective_on:
        scheduled = parse_date("scheduled_effective_on", scheduled_effective_on)
        if scheduled < started:
            raise ValidationError("scheduled_effective_on is before started_on")
    with store.mutation(actor) as actor:
        revision = get_revision(store, revision_id)
        records.require_status("revision", str(revision.revision), revision.status, "draft")
        document = get_document(store, revision.document_id)
        if document.status != "active":
            raise BlockedError(f"document {document.code} is obsolete")
        cleaned = _validate_steps(steps, author=revision.author, started=started)
        open_chain = store.query_one(
            "SELECT id FROM document_approval_chains WHERE revision_id = ? AND status = 'open'",
            (revision_id,),
        )
        if open_chain is not None:
            raise ConflictError(f"revision {revision.revision} already has an open chain")
        chain_id = records.insert_fields(
            store,
            "document_approval_chains",
            {
                "revision_id": revision_id,
                "scheduled_effective_on": scheduled.isoformat() if scheduled else None,
                "started_by": actor,
                "started_on": started.isoformat(),
            },
        )
        for position, (role, person, due) in enumerate(cleaned, start=1):
            fields = {"chain_id": chain_id, "position": position, "role": role}
            fields.update(assignee=person, due_on=due.isoformat())
            records.insert_fields(store, "document_approval_steps", fields)
        detail = f"{document.code} rev {revision.revision}: {len(cleaned)} steps"
        records.audit_change(store, actor, "document.chain_start", "document", document.id, detail)
    return get_chain(store, chain_id)
