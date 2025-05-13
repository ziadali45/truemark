"""Complaint workflow transitions: acknowledge to closure.

The path is received -> acknowledged -> investigating ->
responded -> closed, with rejection possible before a response.
Each step stamps its date, writes a complaint event and audits;
closing requires the response, root cause and corrective action
that make the record worth keeping for management review.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.complaints import (
    COMPLAINT_COLUMNS,
    STATUSES,
    Complaint,
    get_complaint,
    record_complaint_event,
)
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_text


def list_complaints(
    store: Store,
    *,
    status: str | None = None,
    customer_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Complaint]:
    records.validate_status("complaint", status, STATUSES)
    filters = [("status", status), ("customer_id", customer_id)]
    return records.list_filtered(
        store,
        Complaint,
        "complaints",
        COMPLAINT_COLUMNS,
        filters,
        "received_on, code",
        page=(limit, offset),
    )


class ComplaintEvent(NamedTuple):
    id: int
    complaint_id: int
    kind: str
    occurred_on: date
    recorded_by: str
    note: str


def list_complaint_events(store: Store, complaint_id: int) -> list[ComplaintEvent]:
    get_complaint(store, complaint_id)
    return records.list_records(
        store,
        ComplaintEvent,
        "SELECT id, complaint_id, kind, occurred_on, recorded_by, note"
        " FROM complaint_events WHERE complaint_id = ? ORDER BY occurred_on, id",
        (complaint_id,),
    )


def _advance(
    store: Store,
    actor: str,
    complaint_id: int,
    from_status: str,
    to_status: str,
    on: date,
    fields: dict[str, object],
    note: str = "",
) -> Complaint:
    with store.mutation(actor) as actor:
        complaint = get_complaint(store, complaint_id)
        records.require_status("complaint", complaint.code, complaint.status, from_status)
        records.update_fields(store, "complaints", complaint_id, {"status": to_status, **fields})
        record_complaint_event(
            store, complaint_id=complaint_id, kind=to_status, on=on, actor=actor, note=note
        )
        records.audit_change(
            store, actor, f"complaint.{to_status}", "complaint", complaint_id, complaint.code
        )
    return get_complaint(store, complaint_id)


def acknowledge_complaint(
    store: Store, *, actor: str, complaint_id: int, on: str, owner: str | None = None
) -> Complaint:
    day = parse_date("on", on)
    fields: dict[str, object] = {"acknowledged_on": day.isoformat()}
    if owner is not None:
        fields["owner"] = require_text("owner", owner, max_length=120)
    return _advance(store, actor, complaint_id, "received", "acknowledged", day, fields)


def investigate_complaint(
    store: Store, *, actor: str, complaint_id: int, on: str, note: str | None = None
) -> Complaint:
    day = parse_date("on", on)
    return _advance(
        store,
        actor,
        complaint_id,
        "acknowledged",
        "investigating",
        day,
        {},
        note=optional_text("note", note),
    )


def respond_complaint(
    store: Store,
    *,
    actor: str,
    complaint_id: int,
    on: str,
    response: str,
    root_cause: str,
    corrective_action: str | None = None,
) -> Complaint:
    """Record the answer sent to the customer and why it happened.

    Root cause is required at response time, not closure, because
    the customer is entitled to the explanation in the response
    itself; corrective action may still be planned afterwards.
    """
    day = parse_date("on", on)
    fields: dict[str, object] = {
        "responded_on": day.isoformat(),
        "response": require_text("response", response, max_length=2000),
        "root_cause": require_text("root_cause", root_cause, max_length=1000),
        "corrective_action": optional_text("corrective_action", corrective_action),
    }
    return _advance(store, actor, complaint_id, "investigating", "responded", day, fields)


def close_complaint(
    store: Store,
    *,
    actor: str,
    complaint_id: int,
    on: str,
    corrective_action: str | None = None,
    satisfaction: int | None = None,
) -> Complaint:
    """Close a responded complaint, optionally scoring satisfaction.

    A corrective action recorded at response time satisfies the
    closure requirement; otherwise one must be supplied now, so a
    complaint never closes with the cause known but nothing done.
    Satisfaction is the customer's score, recorded only when the
    customer actually gave one; an unscored closure stays null
    rather than defaulting to a flattering midpoint. The closure
    date is the day the laboratory finished, which may be after
    the response the customer received, and both dates stay on
    the record so turnaround reporting can use either honestly.
    """
    day = parse_date("on", on)
    complaint = get_complaint(store, complaint_id)
    action = optional_text("corrective_action", corrective_action) or complaint.corrective_action
    if complaint.status == "responded" and not action:
        raise BlockedError("closing a complaint requires a corrective action")
    if satisfaction is not None and not 1 <= satisfaction <= 5:
        raise ValidationError("satisfaction must be between 1 and 5")
    fields: dict[str, object] = {
        "closed_on": day.isoformat(),
        "corrective_action": action,
        "satisfaction": satisfaction,
    }
    return _advance(store, actor, complaint_id, "responded", "closed", day, fields)


def reject_complaint(
    store: Store, *, actor: str, complaint_id: int, on: str, reason: str
) -> Complaint:
    """Reject a complaint assessed as not substantiated, with reason.

    Rejection is only available before a response is sent: once
    the customer has the laboratory's answer, the complaint must
    run to closure so the answer and its outcome stay linked.
    The reason is stored as the response text, because that is
    what the customer is told, and the closure date marks when
    the laboratory stopped working on it.
    """
    day = parse_date("on", on)
    complaint = get_complaint(store, complaint_id)
    if complaint.status in ("responded", "closed", "rejected"):
        raise BlockedError(f"complaint {complaint.code} is {complaint.status}, cannot reject")
    fields: dict[str, object] = {
        "closed_on": day.isoformat(),
        "response": require_text("reason", reason, max_length=2000),
    }
    return _advance(store, actor, complaint_id, complaint.status, "rejected", day, fields)
