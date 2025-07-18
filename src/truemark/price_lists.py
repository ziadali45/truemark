"""Versioned price lists with effective dating.

A price list is drafted, priced per procedure, then activated for
an effective window. Activating retires any other active list whose
window overlaps, so a date resolves to at most one list price.
Quotations keep snapshotted prices; lists only price new work.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date, parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.money import require_cents
from truemark.procedures import get_procedure
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text

STATUSES = ("draft", "active", "retired")


class PriceList(NamedTuple):
    id: int
    code: str
    name: str
    effective_from: date
    effective_to: date | None
    status: str
    created_by: str
    note: str


class PriceListItem(NamedTuple):
    id: int
    price_list_id: int
    procedure_id: int
    price_cents: int


COLUMNS = "id, code, name, effective_from, effective_to, status, created_by, note"
ITEM_COLUMNS = "id, price_list_id, procedure_id, price_cents"


def create_price_list(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    effective_from: str,
    effective_to: str | None = None,
    note: str | None = None,
) -> PriceList:
    cleaned = require_code("code", code)
    starts = parse_date("effective_from", effective_from)
    ends = optional_date("effective_to", effective_to)
    if ends is not None and ends < starts:
        raise ValidationError(f"effective_to {ends} is before effective_from {starts}")
    with store.mutation(actor) as actor:
        list_id = records.create_coded(
            store,
            actor,
            "price_lists",
            "price list",
            "price_list",
            cleaned,
            {
                "name": require_text("name", name),
                "effective_from": starts.isoformat(),
                "effective_to": ends.isoformat() if ends else None,
                "created_by": actor,
                "note": optional_text("note", note),
            },
            audit_action="price_list.create",
        )
    return get_price_list(store, list_id)


def get_price_list(store: Store, price_list_id: int) -> PriceList:
    return records.get_record(store, PriceList, "price_lists", COLUMNS, price_list_id, "price list")


def list_price_lists(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[PriceList]:
    records.validate_status("price list", status, STATUSES)
    return records.list_filtered(
        store,
        PriceList,
        "price_lists",
        COLUMNS,
        [("status", status)],
        "effective_from DESC, code",
        page=(limit, offset),
    )


def set_price(
    store: Store, *, actor: str, price_list_id: int, procedure_id: int, price_cents: int
) -> PriceListItem:
    price_cents = require_cents("price", price_cents)
    with store.mutation(actor) as actor:
        price_list = get_price_list(store, price_list_id)
        if price_list.status != "draft":
            raise BlockedError(
                f"price list {price_list.code} is {price_list.status}; only draft is priced"
            )
        procedure = get_procedure(store, procedure_id)
        existing = store.query_one(
            "SELECT id FROM price_list_items WHERE price_list_id = ? AND procedure_id = ?",
            (price_list_id, procedure_id),
        )
        if existing is None:
            item_id = records.insert_fields(
                store,
                "price_list_items",
                {
                    "price_list_id": price_list_id,
                    "procedure_id": procedure_id,
                    "price_cents": price_cents,
                },
            )
        else:
            item_id = int(existing["id"])
            records.update_fields(store, "price_list_items", item_id, {"price_cents": price_cents})
        records.audit_change(
            store,
            actor,
            "price_list.price",
            "price_list",
            price_list_id,
            f"{procedure.code}:{price_cents}",
        )
    row = store.query_one(f"SELECT {ITEM_COLUMNS} FROM price_list_items WHERE id = ?", (item_id,))
    if row is None:
        raise ConflictError("price list item vanished")
    return records.from_row(PriceListItem, row)


def price_items(store: Store, price_list_id: int) -> list[PriceListItem]:
    get_price_list(store, price_list_id)
    rows = store.query_all(
        f"SELECT {ITEM_COLUMNS} FROM price_list_items WHERE price_list_id = ?"
        " ORDER BY procedure_id",
        (price_list_id,),
    )
    return [records.from_row(PriceListItem, row) for row in rows]
