"""Consumable items: the catalogue stock is counted against.

Balances live in consumables_stock and are always derived from the
movement ledger, never stored on the item row.
"""

from typing import NamedTuple

from truemark.branches import require_active_branch
from truemark.records import create_coded, flip_active, get_by_code, get_record, list_filtered
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_non_negative_int, require_text

_COLUMNS = "id, code, name, unit, reorder_level, branch_id, active, created_by, note"


class ConsumableItem(NamedTuple):
    id: int
    code: str
    name: str
    unit: str
    reorder_level: int
    branch_id: int | None
    active: bool
    created_by: str
    note: str


def create_item(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    unit: str,
    reorder_level: int = 0,
    branch_id: int | None = None,
    note: str = "",
) -> ConsumableItem:
    code = require_code("code", code)
    fields = {
        "name": require_text("name", name),
        "unit": require_text("unit", unit, max_length=32),
        "reorder_level": require_non_negative_int("reorder_level", reorder_level),
        "branch_id": branch_id,
        "created_by": actor.strip(),
        "note": optional_text("note", note),
    }
    with store.mutation(actor) as actor:
        if branch_id is not None:
            require_active_branch(store, branch_id)
        item_id = create_coded(
            store, actor, "consumable_items", "consumable item", "consumable_item", code, fields
        )
    return get_item(store, item_id)


def get_item(store: Store, item_id: int) -> ConsumableItem:
    return get_record(store, ConsumableItem, "consumable_items", _COLUMNS, item_id, "item")


def get_item_by_code(store: Store, code: str) -> ConsumableItem:
    return get_by_code(store, ConsumableItem, "consumable_items", _COLUMNS, code, "item")


def list_items(
    store: Store,
    *,
    branch_id: int | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[ConsumableItem]:
    filters = [("branch_id", branch_id), ("active", 1 if active_only else None)]
    page = (limit, offset)
    return list_filtered(store, ConsumableItem, "consumable_items", _COLUMNS, filters, "code", page)


def set_item_active(store: Store, *, actor: str, item_id: int, active: bool) -> ConsumableItem:
    with store.mutation(actor) as actor:
        item = get_item(store, item_id)
        flip_active(
            store,
            actor=actor,
            table="consumable_items",
            entity_type="consumable_item",
            entity_id=item_id,
            code=item.code,
            current=item.active,
            active=active,
            action="consumable_item.activate" if active else "consumable_item.deactivate",
            label="consumable item",
        )
    return get_item(store, item_id)
