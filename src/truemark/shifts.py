"""Lab shift handover logs: who handed what to whom, per branch.

A handover records one shift change at one branch: the outgoing
lead writes the summary and the open items, the incoming lead
acknowledges receipt, and items still open at the next change are
carried over explicitly (linked to their origin) instead of being
retyped or quietly dropped. One handover per branch, date and
shift kind; the two leads must differ, because handing over to
yourself is not a handover.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.store import Store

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
