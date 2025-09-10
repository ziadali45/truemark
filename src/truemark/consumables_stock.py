"""Consumable stock movements: the ledger balances derive from.

Quantities are stored signed; callers pass a positive magnitude
except for adjust, which takes the signed delta. No movement may
take an item's balance below zero.
"""

from datetime import date
from typing import NamedTuple

from truemark.consumables import get_item
from truemark.dates import optional_date, parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.jobs import get_job
from truemark.records import audit_change, get_record, insert_fields, list_filtered
from truemark.store import Store
from truemark.validation import (
    optional_text,
    require_choice,
    require_non_negative_int,
    require_positive_int,
    require_text,
)

MOVEMENT_KINDS = ("receive", "issue", "adjust", "expire")
_COLUMNS = (
    "id, item_id, kind, quantity, unit_cost_cents, reason, actor, occurred_on, job_id, expires_on"
)


class ConsumableMovement(NamedTuple):
    id: int
    item_id: int
    kind: str
    quantity: int
    unit_cost_cents: int | None
    reason: str
    actor: str
    occurred_on: date
    job_id: int | None
    expires_on: date | None


def stock_balance(store: Store, item_id: int) -> int:
    """Units on hand, derived from the movement ledger alone."""
    get_item(store, item_id)
    row = store.query_one(
        "SELECT COALESCE(SUM(quantity), 0) FROM consumable_movements WHERE item_id = ?",
        (item_id,),
    )
    return int(row[0]) if row else 0


def _signed_quantity(kind: str, quantity: int) -> int:
    if kind == "adjust":
        if quantity == 0:
            raise ValidationError("adjust quantity must not be zero")
        return quantity
    magnitude = require_positive_int("quantity", quantity)
    return magnitude if kind == "receive" else -magnitude


def record_movement(
    store: Store,
    *,
    actor: str,
    item_id: int,
    kind: str,
    quantity: int,
    occurred_on: str,
    reason: str = "",
    unit_cost_cents: int | None = None,
    job_id: int | None = None,
    expires_on: str | None = None,
) -> ConsumableMovement:
    """Record one movement, refusing to drive stock negative.

    Cost and expiry belong to receipts; a reason is mandatory for
    adjust/expire so corrections and write-offs stay explainable.
    """
    kind = require_choice("kind", kind, MOVEMENT_KINDS)
    delta = _signed_quantity(kind, quantity)
    occurred = parse_date("occurred_on", occurred_on)
    expires = optional_date("expires_on", expires_on)
    if kind in ("adjust", "expire"):
        reason = require_text("reason", reason)
    else:
        reason = optional_text("reason", reason)
    if unit_cost_cents is not None:
        if kind != "receive":
            raise ValidationError("unit_cost_cents belongs to receive movements only")
        unit_cost_cents = require_non_negative_int("unit_cost_cents", unit_cost_cents)
    if expires is not None and (kind != "receive" or expires < occurred):
        raise ValidationError("expires_on is a receipt date on or after occurred_on")
    with store.mutation(actor) as actor:
        item = get_item(store, item_id)
        if not item.active:
            raise BlockedError(f"consumable item {item.code} is inactive")
        if job_id is not None:
            get_job(store, job_id)
        balance = stock_balance(store, item_id)
        if balance + delta < 0:
            raise BlockedError(
                f"{kind} of {-delta} exceeds stock of {item.code} ({balance} {item.unit})"
            )
        movement_id = insert_fields(
            store,
            "consumable_movements",
            {
                "item_id": item_id,
                "kind": kind,
                "quantity": delta,
                "unit_cost_cents": unit_cost_cents,
                "reason": reason,
                "actor": actor,
                "occurred_on": occurred.isoformat(),
                "job_id": job_id,
                "expires_on": expires.isoformat() if expires else None,
            },
        )
        detail = f"{item.code} {delta:+d} -> {balance + delta}"
        audit_change(store, actor, f"consumable.{kind}", "consumable_item", item_id, detail)
    return get_movement(store, movement_id)


def get_movement(store: Store, movement_id: int) -> ConsumableMovement:
    table = "consumable_movements"
    return get_record(store, ConsumableMovement, table, _COLUMNS, movement_id, "movement")


def list_movements(
    store: Store,
    item_id: int,
    *,
    kind: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ConsumableMovement]:
    get_item(store, item_id)
    if kind is not None:
        require_choice("kind", kind, MOVEMENT_KINDS)
    filters = [("item_id", item_id), ("kind", kind)]
    table = "consumable_movements"
    return list_filtered(
        store, ConsumableMovement, table, _COLUMNS, filters, "occurred_on, id", (limit, offset)
    )
