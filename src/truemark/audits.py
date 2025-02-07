"""Internal audits: plans, execution and completion.

An audit is planned, started, then completed with a conclusion.
Completing while major findings are still open is refused: the
finding/CAPA trail must be closed or explicitly carried, and
silently completing would hide it.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.branches import require_active_branch
from truemark.dates import parse_date
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text


class InternalAudit(NamedTuple):
    id: int
    code: str
    title: str
    scope: str
    lead_auditor: str
    branch_id: int | None
    planned_on: date
    started_on: date | None
    completed_on: date | None
    status: str
    conclusion: str = ""


_COLUMNS = (
    "id, code, title, scope, lead_auditor, branch_id, planned_on,"
    " started_on, completed_on, status, conclusion"
)
_STATUSES = ("planned", "in_progress", "completed", "cancelled")


def create_audit(
    store: Store,
    *,
    actor: str,
    code: str,
    title: str,
    scope: str,
    lead_auditor: str,
    planned_on: str,
    branch_id: int | None = None,
) -> InternalAudit:
    cleaned_code = require_code("code", code)
    planned = parse_date("planned_on", planned_on)
    if branch_id is not None:
        require_active_branch(store, branch_id)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "internal_audits", cleaned_code, "audit")
        audit_id = store.insert(
            "INSERT INTO internal_audits (code, title, scope, lead_auditor, branch_id,"
            " planned_on) VALUES (?, ?, ?, ?, ?, ?)",
            (
                cleaned_code,
                require_text("title", title),
                require_text("scope", scope, max_length=500),
                require_text("lead_auditor", lead_auditor, max_length=120),
                branch_id,
                planned.isoformat(),
            ),
        )
        records.audit_created(
            store, actor=actor, entity_type="internal_audit", entity_id=audit_id, code=cleaned_code
        )
    return get_audit(store, audit_id)


def get_audit(store: Store, audit_id: int) -> InternalAudit:
    return records.get_record(store, InternalAudit, "internal_audits", _COLUMNS, audit_id, "audit")


def list_audits(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[InternalAudit]:
    if status is not None and status not in _STATUSES:
        raise ValidationError(f"unknown audit status: {status}")
    return records.list_page(
        store,
        InternalAudit,
        f"SELECT {_COLUMNS} FROM internal_audits"
        " WHERE (? IS NULL OR status = ?) ORDER BY planned_on, code",
        (status, status),
        limit=limit,
        offset=offset,
    )


def start_audit(store: Store, *, actor: str, audit_id: int, started_on: str) -> InternalAudit:
    started = parse_date("started_on", started_on)
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        if audit.status != "planned":
            raise InvalidTransitionError(f"audit {audit.code} is {audit.status}, not planned")
        store.execute(
            "UPDATE internal_audits SET status = 'in_progress', started_on = ? WHERE id = ?",
            (started.isoformat(), audit_id),
        )
        records.audit_change(store, actor, "audit.start", "internal_audit", audit_id, audit.code)
    return get_audit(store, audit_id)


def complete_audit(
    store: Store, *, actor: str, audit_id: int, completed_on: str, conclusion: str
) -> InternalAudit:
    completed = parse_date("completed_on", completed_on)
    cleaned_conclusion = require_text("conclusion", conclusion, max_length=1000)
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        if audit.status != "in_progress":
            raise InvalidTransitionError(f"audit {audit.code} is {audit.status}, not in progress")
        if audit.started_on is not None and completed < audit.started_on:
            raise ValidationError("completed_on is before started_on")
        open_major = store.query_one(
            "SELECT COUNT(*) AS n FROM audit_findings WHERE audit_id = ?"
            " AND severity = 'major' AND status = 'open'",
            (audit_id,),
        )
        if open_major is not None and int(open_major["n"]) > 0:
            raise BlockedError(
                f"audit {audit.code} has {int(open_major['n'])} open major finding(s)"
            )
        store.execute(
            "UPDATE internal_audits SET status = 'completed', completed_on = ?,"
            " conclusion = ? WHERE id = ?",
            (completed.isoformat(), cleaned_conclusion, audit_id),
        )
        records.audit_change(store, actor, "audit.complete", "internal_audit", audit_id, audit.code)
    return get_audit(store, audit_id)


def cancel_audit(store: Store, *, actor: str, audit_id: int, reason: str = "") -> InternalAudit:
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        if audit.status == "completed":
            raise InvalidTransitionError(f"audit {audit.code} is completed and cannot be cancelled")
        if audit.status == "cancelled":
            raise InvalidTransitionError(f"audit {audit.code} is already cancelled")
        store.execute("UPDATE internal_audits SET status = 'cancelled' WHERE id = ?", (audit_id,))
        detail = optional_text("reason", reason) or audit.code
        records.audit_change(store, actor, "audit.cancel", "internal_audit", audit_id, detail)
    return get_audit(store, audit_id)
