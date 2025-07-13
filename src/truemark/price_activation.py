"""Activating price lists and resolving the price on a date."""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.errors import BlockedError
from truemark.price_lists import PriceList, get_price_list, price_items
from truemark.procedures import get_procedure
from truemark.store import Store


class ResolvedPrice(NamedTuple):
    procedure_id: int
    procedure_code: str
    on: date
    price_cents: int
    source: str
    price_list_code: str


def _overlaps(first: PriceList, second: PriceList) -> bool:
    first_end = first.effective_to or date.max
    second_end = second.effective_to or date.max
    return first.effective_from <= second_end and second.effective_from <= first_end


def activate_price_list(store: Store, *, actor: str, price_list_id: int) -> PriceList:
    price_list = get_price_list(store, price_list_id)
    if price_list.status != "draft":
        raise BlockedError(
            f"price list {price_list.code} is {price_list.status}; only draft activates"
        )
    if not price_items(store, price_list_id):
        raise BlockedError(f"price list {price_list.code} has no prices")
    with store.mutation(actor) as actor:
        rows = store.query_all(
            "SELECT id FROM price_lists WHERE status = 'active' AND id <> ?", (price_list_id,)
        )
        for row in rows:
            other = get_price_list(store, int(row["id"]))
            if _overlaps(price_list, other):
                records.update_fields(store, "price_lists", other.id, {"status": "retired"})
                records.audit_change(
                    store, actor, "price_list.retire", "price_list", other.id, other.code
                )
        records.update_fields(store, "price_lists", price_list_id, {"status": "active"})
        records.audit_change(
            store, actor, "price_list.activate", "price_list", price_list_id, price_list.code
        )
    return get_price_list(store, price_list_id)


def retire_price_list(store: Store, *, actor: str, price_list_id: int) -> PriceList:
    price_list = get_price_list(store, price_list_id)
    if price_list.status == "retired":
        raise BlockedError(f"price list {price_list.code} is already retired")
    with store.mutation(actor) as actor:
        records.update_fields(store, "price_lists", price_list_id, {"status": "retired"})
        records.audit_change(
            store, actor, "price_list.retire", "price_list", price_list_id, price_list.code
        )
    return get_price_list(store, price_list_id)


def active_price_list(store: Store, *, on: date) -> PriceList | None:
    row = store.query_one(
        "SELECT id FROM price_lists WHERE status = 'active'"
        " AND effective_from <= ? AND (effective_to IS NULL OR effective_to >= ?)"
        " ORDER BY effective_from DESC, code",
        (on.isoformat(), on.isoformat()),
    )
    return get_price_list(store, int(row["id"])) if row is not None else None


def resolve_price(store: Store, procedure_id: int, *, on: date) -> ResolvedPrice:
    """List price on ``on``, falling back to the procedure list price."""
    procedure = get_procedure(store, procedure_id)
    price_list = active_price_list(store, on=on)
    if price_list is not None:
        row = store.query_one(
            "SELECT price_cents FROM price_list_items WHERE price_list_id = ? AND procedure_id = ?",
            (price_list.id, procedure_id),
        )
        if row is not None:
            return ResolvedPrice(
                procedure_id,
                procedure.code,
                on,
                int(row["price_cents"]),
                "price_list",
                price_list.code,
            )
    return ResolvedPrice(procedure_id, procedure.code, on, procedure.price_cents, "procedure", "")


def price_changes(store: Store, price_list_id: int) -> list[ResolvedPrice]:
    """Each priced procedure against its current procedure list price."""
    price_list = get_price_list(store, price_list_id)
    changes: list[ResolvedPrice] = []
    for item in price_items(store, price_list_id):
        procedure = get_procedure(store, item.procedure_id)
        changes.append(
            ResolvedPrice(
                item.procedure_id,
                procedure.code,
                price_list.effective_from,
                item.price_cents - procedure.price_cents,
                "change",
                price_list.code,
            )
        )
    return changes
