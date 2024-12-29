"""External recalibration orders for reference standards.

A standard due for recalibration is ordered from an external lab,
sent out, and received back with new calibration dates and a new
traceability reference. Receiving is the only path that updates the
standard's calibration window, and it is audited with both the old
and new values. While an order is sent, the standard is away: new
orders for it are refused.
"""

from datetime import date
from enum import Enum
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date, parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.records import audit_change, ensure_unique_code
from truemark.standards import get_standard
from truemark.store import Store
from truemark.validation import require_code, require_text


class OrderStatus(str, Enum):
    DRAFT = "draft"
    SENT = "sent"
    RECEIVED = "received"
    CANCELLED = "cancelled"


class StandardOrder(NamedTuple):
    id: int
    code: str
    standard_id: int
    vendor: str
    status: OrderStatus
    ordered_on: date
    expected_on: date | None = None
    sent_on: date | None = None
    received_on: date | None = None
    new_calibrated_on: date | None = None
    new_expires_on: date | None = None
    new_traceability_ref: str = ""
    cost_cents: int = 0
    notes: str = ""


_COLUMNS = (
    "id, code, standard_id, vendor, status, ordered_on, expected_on, sent_on,"
    " received_on, new_calibrated_on, new_expires_on, new_traceability_ref,"
    " cost_cents, notes"
)


def create_order(
    store: Store,
    *,
    actor: str,
    code: str,
    standard_id: int,
    vendor: str,
    ordered_on: str,
    expected_on: str | None = None,
    cost_cents: int = 0,
    notes: str = "",
) -> StandardOrder:
    cleaned = require_code("code", code)
    ordered = parse_date("ordered_on", ordered_on)
    expected = optional_date("expected_on", expected_on)
    if expected is not None and expected < ordered:
        raise ValidationError("expected_on must not be before ordered_on")
    if cost_cents < 0:
        raise ValidationError("cost must not be negative")
    standard = get_standard(store, standard_id)
    if not standard.active:
        raise BlockedError(f"standard {standard.code} is retired")
    open_order = store.query_one(
        "SELECT code FROM standard_orders WHERE standard_id = ? AND status IN ('draft', 'sent')",
        (standard_id,),
    )
    if open_order is not None:
        raise BlockedError(f"standard {standard.code} already has open order {open_order['code']}")
    params = (
        cleaned,
        standard_id,
        require_text("vendor", vendor),
        ordered.isoformat(),
        expected.isoformat() if expected else None,
        cost_cents,
        notes.strip(),
    )
    with store.mutation(actor) as actor:
        ensure_unique_code(store, "standard_orders", cleaned, "standard order")
        order_id = store.insert(
            "INSERT INTO standard_orders"
            " (code, standard_id, vendor, ordered_on, expected_on, cost_cents, notes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            params,
        )
        audit_change(store, actor, "standard_order.create", "standard", standard_id, cleaned)
    return get_order(store, order_id)


def get_order(store: Store, order_id: int) -> StandardOrder:
    return records.get_record(
        store, StandardOrder, "standard_orders", _COLUMNS, order_id, "standard order"
    )


def list_orders(
    store: Store, *, standard_id: int | None = None, status: str | None = None
) -> list[StandardOrder]:
    if standard_id is not None:
        get_standard(store, standard_id)
    parsed: str | None = None
    if status is not None:
        try:
            parsed = OrderStatus(status.strip().lower()).value
        except ValueError:
            raise ValidationError(f"unknown order status: {status!r}") from None
    where, params = records.where_clause([("standard_id", standard_id), ("status", parsed)])
    return records.list_records(
        store,
        StandardOrder,
        f"SELECT {_COLUMNS} FROM standard_orders{where} ORDER BY ordered_on, code",
        params,
    )
