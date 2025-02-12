"""Corrective and preventive actions (CAPA) with verification.

An action is opened against an audit finding or a nonconformance
(or standalone for preventive work), completed by its owner, then
verified by someone other than the owner. Only verified actions
let their finding close.

Corrective actions address a detected nonconformity and its root
cause; preventive actions address a potential one before it bites.
The register keeps both in one place so management review can see
the whole improvement backlog, its owners and its due dates.
Verification is deliberately separated from completion: the owner
asserts the work is done, an independent verifier asserts it
worked. Overdue actions surface in audit_report.overdue_capa.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.audit_findings import get_finding
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text


class CapaAction(NamedTuple):
    id: int
    code: str
    finding_id: int | None
    nonconformance_id: int | None
    kind: str
    description: str
    owner: str
    due_on: date
    status: str
    completed_on: date | None = None
    completion_note: str = ""
    verified_by: str = ""
    verified_on: date | None = None
    verification_note: str = ""


_COLUMNS = (
    "id, code, finding_id, nonconformance_id, kind, description, owner, due_on,"
    " status, completed_on, completion_note, verified_by, verified_on, verification_note"
)


def create_action(
    store: Store,
    *,
    actor: str,
    code: str,
    kind: str,
    description: str,
    owner: str,
    due_on: str,
    finding_id: int | None = None,
    nonconformance_id: int | None = None,
) -> CapaAction:
    cleaned_code = require_code("code", code)
    if kind not in ("corrective", "preventive"):
        raise ValidationError("kind must be corrective or preventive")
    due = parse_date("due_on", due_on)
    with store.mutation(actor) as actor:
        if finding_id is not None:
            finding = get_finding(store, finding_id)
            if finding.status != "open":
                raise BlockedError(f"finding {finding.code} is closed")
        if nonconformance_id is not None:
            records.require_row(
                store,
                "SELECT id FROM nonconformances WHERE id = ?",
                (nonconformance_id,),
                f"nonconformance not found: {nonconformance_id}",
            )
        records.ensure_unique_code(store, "capa_actions", cleaned_code, "CAPA action")
        action_id = store.insert(
            "INSERT INTO capa_actions (code, finding_id, nonconformance_id, kind,"
            " description, owner, due_on) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                cleaned_code,
                finding_id,
                nonconformance_id,
                kind,
                require_text("description", description, max_length=1000),
                require_text("owner", owner, max_length=120),
                due.isoformat(),
            ),
        )
        records.audit_change(store, actor, "capa.create", "capa_action", action_id, cleaned_code)
    return get_action(store, action_id)


def get_action(store: Store, action_id: int) -> CapaAction:
    return records.get_record(store, CapaAction, "capa_actions", _COLUMNS, action_id, "CAPA action")


def list_actions(
    store: Store,
    *,
    status: str | None = None,
    owner: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[CapaAction]:
    records.validate_status("CAPA", status, ("open", "done", "verified", "cancelled"))
    return records.list_page(
        store,
        CapaAction,
        f"SELECT {_COLUMNS} FROM capa_actions WHERE (? IS NULL OR status = ?)"
        " AND (? IS NULL OR owner = ?) ORDER BY due_on, code",
        (status, status, owner, owner),
        limit=limit,
        offset=offset,
    )


def complete_action(
    store: Store, *, actor: str, action_id: int, completed_on: str, note: str = ""
) -> CapaAction:
    completed = parse_date("completed_on", completed_on)
    with store.mutation(actor) as actor:
        action = get_action(store, action_id)
        records.require_status("CAPA", action.code, action.status, "open")
        records.update_fields(
            store,
            "capa_actions",
            action_id,
            {
                "status": "done",
                "completed_on": completed.isoformat(),
                "completion_note": optional_text("note", note, max_length=1000),
            },
        )
        records.audit_change(store, actor, "capa.complete", "capa_action", action_id, action.code)
    return get_action(store, action_id)
