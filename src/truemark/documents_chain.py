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
from truemark.documents_approve import approve_revision
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_text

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


def _get_step(store: Store, step_id: int) -> ApprovalStep:
    table = "document_approval_steps"
    return records.get_record(store, ApprovalStep, table, _STEP, step_id, "approval step")


def _finish_chain(store: Store, chain: ApprovalChain, status: str, on: date) -> None:
    fields: dict[str, object] = {"status": status, "completed_on": on.isoformat()}
    records.update_fields(store, "document_approval_chains", chain.id, fields)


def decide_step(
    store: Store,
    *,
    actor: str,
    step_id: int,
    decision: str,
    decided_on: str,
    comment: str | None = None,
) -> ApprovalStep:
    """Approve or reject the current step; only its assignee may decide."""
    require_choice("decision", decision, ("approve", "reject"))
    decided = parse_date("decided_on", decided_on)
    note = optional_text("comment", comment, max_length=1000)
    if decision == "reject" and not note:
        raise ValidationError("a rejection must carry a comment for the author")
    with store.mutation(actor) as actor:
        step = _get_step(store, step_id)
        chain = get_chain(store, step.chain_id)
        records.require_status("approval chain", str(chain.id), chain.status, "open")
        if step.status != "pending":
            raise BlockedError(f"step {step.position} is already {step.status}")
        if actor != step.assignee:
            raise BlockedError(f"step {step.position} is assigned to {step.assignee}, not {actor}")
        if decided < chain.started_on:
            raise ValidationError("decided_on is before the chain started")
        earlier = [s for s in chain_steps(store, chain.id) if s.position < step.position]
        if any(s.status != "approved" for s in earlier):
            raise BlockedError("earlier chain steps must approve before this one")
        revision = get_revision(store, chain.revision_id)
        outcome = "approved" if decision == "approve" else "rejected"
        fields: dict[str, object] = {"status": outcome, "decided_by": actor, "comment": note}
        fields["decided_on"] = decided.isoformat()
        records.update_fields(store, "document_approval_steps", step_id, fields)
        steps = chain_steps(store, chain.id)
        if decision == "reject":
            for later in steps:
                if later.position > step.position and later.status == "pending":
                    records.update_fields(
                        store, "document_approval_steps", later.id, {"status": "skipped"}
                    )
            _finish_chain(store, chain, "rejected", decided)
        elif all(s.status == "approved" for s in steps):
            _finish_chain(store, chain, "approved", decided)
            effective = max(chain.scheduled_effective_on or decided, decided)
            approve_revision(
                store,
                actor=actor,
                revision_id=chain.revision_id,
                approved_on=decided.isoformat(),
                effective_on=effective.isoformat(),
            )
        detail = f"rev {revision.revision} step {step.position} ({step.role}): {outcome}"
        records.audit_change(
            store, actor, f"document.chain_{outcome}", "document", revision.document_id, detail
        )
    return _get_step(store, step_id)


def cancel_chain(store: Store, *, actor: str, chain_id: int, cancelled_on: str) -> ApprovalChain:
    day = parse_date("cancelled_on", cancelled_on)
    with store.mutation(actor) as actor:
        chain = get_chain(store, chain_id)
        records.require_status("approval chain", str(chain_id), chain.status, "open")
        if day < chain.started_on:
            raise ValidationError("cancelled_on is before the chain started")
        for step in chain_steps(store, chain_id):
            if step.status == "pending":
                records.update_fields(
                    store, "document_approval_steps", step.id, {"status": "skipped"}
                )
        _finish_chain(store, chain, "cancelled", day)
        revision = get_revision(store, chain.revision_id)
        detail = f"chain {chain_id}"
        records.audit_change(
            store, actor, "document.chain_cancel", "document", revision.document_id, detail
        )
    return get_chain(store, chain_id)


def reschedule_effective(
    store: Store, *, actor: str, chain_id: int, effective_on: str
) -> ApprovalChain:
    """Move the scheduled effective date of an open chain."""
    day = parse_date("effective_on", effective_on)
    with store.mutation(actor) as actor:
        chain = get_chain(store, chain_id)
        records.require_status("approval chain", str(chain_id), chain.status, "open")
        if day < chain.started_on:
            raise ValidationError("effective_on is before the chain started")
        records.update_fields(
            store,
            "document_approval_chains",
            chain_id,
            {"scheduled_effective_on": day.isoformat()},
        )
        revision = get_revision(store, chain.revision_id)
        detail = f"chain {chain_id} effective {day.isoformat()}"
        records.audit_change(
            store, actor, "document.chain_reschedule", "document", revision.document_id, detail
        )
    return get_chain(store, chain_id)
