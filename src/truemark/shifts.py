"""Lab shift handover logs: who handed what to whom, per branch.

A handover records one shift change at one branch: the outgoing
lead writes the summary and the open items, the incoming lead
acknowledges receipt, and items still open at the next change are
carried over explicitly (linked to their origin) instead of being
retyped or quietly dropped. One handover per branch, date and
shift kind; the two leads must differ, because handing over to
yourself is not a handover at all."""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.branches import require_active_branch
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code, require_text

SHIFT_KINDS = ("day", "evening", "night")
PRIORITIES = ("low", "normal", "high", "critical")


class ShiftHandover(NamedTuple):
    id: int
    code: str
    branch_id: int
    shift_date: date
    shift_kind: str
    outgoing_lead: str
    incoming_lead: str
    status: str
    summary: str = ""
    created_by: str = ""
    acknowledged_by: str = ""
    acknowledged_on: date | None = None
    closed_on: date | None = None


class HandoverItem(NamedTuple):
    id: int
    handover_id: int
    position: int
    title: str
    detail: str = ""
    priority: str = "normal"
    status: str = "open"
    carried_from_item_id: int | None = None
    resolved_by: str = ""
    resolved_on: date | None = None
    resolution: str = ""


_COLUMNS = (
    "id, code, branch_id, shift_date, shift_kind, outgoing_lead, incoming_lead,"
    " status, summary, created_by, acknowledged_by, acknowledged_on, closed_on"
)
_ITEM_COLUMNS = (
    "id, handover_id, position, title, detail, priority, status,"
    " carried_from_item_id, resolved_by, resolved_on, resolution"
)


def get_handover(store: Store, handover_id: int) -> ShiftHandover:
    return records.get_record(
        store, ShiftHandover, "shift_handovers", _COLUMNS, handover_id, "shift handover"
    )


def list_handovers(
    store: Store,
    *,
    branch_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ShiftHandover]:
    records.validate_status("handover", status, ("open", "acknowledged", "closed"))
    return records.list_filtered(
        store,
        ShiftHandover,
        "shift_handovers",
        _COLUMNS,
        [("branch_id", branch_id), ("status", status)],
        "shift_date DESC, id DESC",
        (limit, offset),
    )


def list_items(store: Store, handover_id: int) -> list[HandoverItem]:
    get_handover(store, handover_id)
    return records.list_records(
        store,
        HandoverItem,
        f"SELECT {_ITEM_COLUMNS} FROM handover_items WHERE handover_id = ? ORDER BY position",
        (handover_id,),
    )


def _next_position(store: Store, handover_id: int) -> int:
    row = records.require_row(
        store,
        "SELECT COALESCE(MAX(position), 0) AS top FROM handover_items WHERE handover_id = ?",
        (handover_id,),
        "handover item position query returned no row",
    )
    return int(row["top"]) + 1


def _insert_item(
    store: Store,
    handover_id: int,
    *,
    title: str,
    detail: str,
    priority: str,
    carried_from: int | None,
) -> int:
    return records.insert_fields(
        store,
        "handover_items",
        {
            "handover_id": handover_id,
            "position": _next_position(store, handover_id),
            "title": title,
            "detail": detail,
            "priority": priority,
            "carried_from_item_id": carried_from,
        },
    )


def create_handover(
    store: Store,
    *,
    actor: str,
    code: str,
    branch_id: int,
    shift_date: str,
    shift_kind: str,
    outgoing_lead: str,
    incoming_lead: str,
    summary: str = "",
    carry_from_id: int | None = None,
) -> ShiftHandover:
    """Open a handover, optionally carrying open items from a prior one.

    Carried items are copied as new open items linked to their
    origin, and the origin items are marked ``carried`` so the
    chain of custody for an unresolved issue stays visible.
    """
    cleaned_code = require_code("code", code)
    kind = require_choice("shift_kind", shift_kind, SHIFT_KINDS)
    day = parse_date("shift_date", shift_date)
    outgoing = require_text("outgoing_lead", outgoing_lead, max_length=120)
    incoming = require_text("incoming_lead", incoming_lead, max_length=120)
    if outgoing == incoming:
        raise ValidationError("outgoing_lead and incoming_lead must differ")
    with store.mutation(actor) as actor:
        require_active_branch(store, branch_id)
        clash = store.query_one(
            "SELECT code FROM shift_handovers"
            " WHERE branch_id = ? AND shift_date = ? AND shift_kind = ?",
            (branch_id, day.isoformat(), kind),
        )
        if clash is not None:
            raise ConflictError(f"handover {clash['code']} already covers this branch shift")
        carried: list[HandoverItem] = []
        if carry_from_id is not None:
            source = get_handover(store, carry_from_id)
            if source.branch_id != branch_id:
                raise ValidationError("carry-over source is a different branch")
            if source.shift_date >= day:
                raise ValidationError("carry-over source must be an earlier shift")
            carried = [item for item in list_items(store, carry_from_id) if item.status == "open"]
        handover_id = records.create_coded(
            store,
            actor,
            "shift_handovers",
            "shift handover",
            "shift_handover",
            cleaned_code,
            {
                "branch_id": branch_id,
                "shift_date": day.isoformat(),
                "shift_kind": kind,
                "outgoing_lead": outgoing,
                "incoming_lead": incoming,
                "summary": optional_text("summary", summary, max_length=2000),
                "created_by": actor,
            },
        )
        for item in carried:
            _insert_item(
                store,
                handover_id,
                title=item.title,
                detail=item.detail,
                priority=item.priority,
                carried_from=item.id,
            )
            records.update_fields(store, "handover_items", item.id, {"status": "carried"})
        if carried:
            records.audit_change(
                store,
                actor,
                "shift_handover.carry_over",
                "shift_handover",
                handover_id,
                f"{cleaned_code}:{len(carried)} items",
            )
    return get_handover(store, handover_id)


def add_item(
    store: Store,
    *,
    actor: str,
    handover_id: int,
    title: str,
    detail: str = "",
    priority: str = "normal",
) -> HandoverItem:
    cleaned_title = require_text("title", title, max_length=200)
    level = require_choice("priority", priority, PRIORITIES)
    with store.mutation(actor) as actor:
        handover = get_handover(store, handover_id)
        if handover.status == "closed":
            raise BlockedError(f"handover {handover.code} is closed")
        item_id = _insert_item(
            store,
            handover_id,
            title=cleaned_title,
            detail=optional_text("detail", detail, max_length=1000),
            priority=level,
            carried_from=None,
        )
        records.audit_change(
            store, actor, "handover_item.create", "handover_item", item_id, cleaned_title
        )
    return records.get_record(
        store, HandoverItem, "handover_items", _ITEM_COLUMNS, item_id, "handover item"
    )


def acknowledge_handover(
    store: Store, *, actor: str, handover_id: int, acknowledged_on: str
) -> ShiftHandover:
    """Incoming lead confirms receipt; nobody else may acknowledge."""
    day = parse_date("acknowledged_on", acknowledged_on)
    with store.mutation(actor) as actor:
        handover = get_handover(store, handover_id)
        records.require_status("handover", handover.code, handover.status, "open")
        if actor != handover.incoming_lead:
            raise BlockedError(
                f"only incoming lead {handover.incoming_lead} may acknowledge {handover.code}"
            )
        if day < handover.shift_date:
            raise ValidationError("acknowledged_on is before shift_date")
        records.update_fields(
            store,
            "shift_handovers",
            handover_id,
            {
                "status": "acknowledged",
                "acknowledged_by": actor,
                "acknowledged_on": day.isoformat(),
            },
        )
        records.audit_change(
            store, actor, "shift_handover.acknowledge", "shift_handover", handover_id, handover.code
        )
    return get_handover(store, handover_id)


def resolve_item(
    store: Store, *, actor: str, item_id: int, resolved_on: str, resolution: str = ""
) -> HandoverItem:
    day = parse_date("resolved_on", resolved_on)
    with store.mutation(actor) as actor:
        item = records.get_record(
            store, HandoverItem, "handover_items", _ITEM_COLUMNS, item_id, "handover item"
        )
        if item.status != "open":
            raise BlockedError(f"handover item {item.title!r} is {item.status}, not open")
        handover = get_handover(store, item.handover_id)
        if day < handover.shift_date:
            raise ValidationError("resolved_on is before shift_date")
        records.update_fields(
            store,
            "handover_items",
            item_id,
            {
                "status": "resolved",
                "resolved_by": actor,
                "resolved_on": day.isoformat(),
                "resolution": optional_text("resolution", resolution, max_length=1000),
            },
        )
        records.audit_change(
            store, actor, "handover_item.resolve", "handover_item", item_id, item.title
        )
    return records.get_record(
        store, HandoverItem, "handover_items", _ITEM_COLUMNS, item_id, "handover item"
    )


def close_handover(store: Store, *, actor: str, handover_id: int, closed_on: str) -> ShiftHandover:
    """Close an acknowledged handover with no open critical items."""
    day = parse_date("closed_on", closed_on)
    with store.mutation(actor) as actor:
        handover = get_handover(store, handover_id)
        records.require_status("handover", handover.code, handover.status, "acknowledged")
        if handover.acknowledged_on is not None and day < handover.acknowledged_on:
            raise ValidationError("closed_on is before acknowledged_on")
        critical = [
            item
            for item in list_items(store, handover_id)
            if item.status == "open" and item.priority == "critical"
        ]
        if critical:
            raise BlockedError(
                f"handover {handover.code} still has {len(critical)} open critical item(s)"
            )
        records.update_fields(
            store,
            "shift_handovers",
            handover_id,
            {"status": "closed", "closed_on": day.isoformat()},
        )
        records.audit_change(
            store, actor, "shift_handover.close", "shift_handover", handover_id, handover.code
        )
    return get_handover(store, handover_id)
