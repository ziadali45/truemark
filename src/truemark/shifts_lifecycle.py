"""Shift handover lifecycle: acknowledge, resolve items, close.

Split from shifts.py, which owns creation and carry-over. The
incoming lead alone acknowledges; closing is refused while a
critical item is still open, so a critical problem cannot be
filed away by closing the shift that raised it.
"""

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.shifts import _ITEM_COLUMNS, HandoverItem, ShiftHandover, get_handover, list_items
from truemark.store import Store
from truemark.validation import optional_text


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
