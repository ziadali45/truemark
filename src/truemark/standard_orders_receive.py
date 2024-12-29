"""Sending, receiving and overdue tracking for standard orders."""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.records import audit_change
from truemark.standard_orders import OrderStatus, StandardOrder, get_order, list_orders
from truemark.standards import get_standard
from truemark.store import Store
from truemark.validation import require_text


def _apply(
    store: Store,
    actor: str,
    order: StandardOrder,
    sql: str,
    params: tuple[object, ...],
    action: str,
) -> StandardOrder:
    with store.mutation(actor) as actor:
        store.execute(sql, params)
        audit_change(store, actor, action, "standard", order.standard_id, order.code)
    return get_order(store, order.id)


def send_order(store: Store, *, actor: str, order_id: int, sent_on: str) -> StandardOrder:
    order = get_order(store, order_id)
    if order.status is not OrderStatus.DRAFT:
        raise BlockedError(f"order {order.code} is {order.status.value}; only draft can be sent")
    sent = parse_date("sent_on", sent_on)
    if sent < order.ordered_on:
        raise ValidationError("sent_on must not be before ordered_on")
    sql = "UPDATE standard_orders SET status = 'sent', sent_on = ? WHERE id = ?"
    return _apply(store, actor, order, sql, (sent.isoformat(), order_id), "standard_order.send")


def cancel_order(store: Store, *, actor: str, order_id: int) -> StandardOrder:
    order = get_order(store, order_id)
    if order.status not in (OrderStatus.DRAFT, OrderStatus.SENT):
        raise BlockedError(f"order {order.code} is {order.status.value} and cannot be cancelled")
    sql = "UPDATE standard_orders SET status = 'cancelled' WHERE id = ?"
    return _apply(store, actor, order, sql, (order_id,), "standard_order.cancel")


def receive_order(
    store: Store,
    *,
    actor: str,
    order_id: int,
    received_on: str,
    calibrated_on: str,
    expires_on: str,
    traceability_ref: str,
) -> StandardOrder:
    """Receive a sent standard back and renew its calibration window."""
    order = get_order(store, order_id)
    if order.status is not OrderStatus.SENT:
        raise BlockedError(f"order {order.code} is {order.status.value}; only sent can be received")
    received = parse_date("received_on", received_on)
    calibrated = parse_date("calibrated_on", calibrated_on)
    expires = parse_date("expires_on", expires_on)
    if expires <= calibrated:
        raise ValidationError("expires_on must be after calibrated_on")
    if order.sent_on is not None and received < order.sent_on:
        raise ValidationError("received_on must not be before sent_on")
    if calibrated > received:
        raise ValidationError("calibrated_on must not be after received_on")
    reference = require_text("traceability_ref", traceability_ref)
    standard = get_standard(store, order.standard_id)
    with store.mutation(actor) as actor:
        order_params = (received.isoformat(), calibrated.isoformat(), expires.isoformat())
        store.execute(
            "UPDATE standard_orders SET status = 'received', received_on = ?,"
            " new_calibrated_on = ?, new_expires_on = ?, new_traceability_ref = ?"
            " WHERE id = ?",
            (*order_params, reference, order_id),
        )
        store.execute(
            "UPDATE reference_standards SET calibrated_on = ?, expires_on = ?,"
            " traceability_ref = ? WHERE id = ?",
            (calibrated.isoformat(), expires.isoformat(), reference, order.standard_id),
        )
        detail = (
            f"{order.code}: {standard.calibrated_on}..{standard.expires_on}"
            f" -> {calibrated}..{expires} ({reference})"
        )
        audit_change(store, actor, "standard_order.receive", "standard", order.standard_id, detail)
    return get_order(store, order_id)


class OverdueOrder(NamedTuple):
    order_code: str
    standard_code: str
    vendor: str
    expected_on: date
    days_overdue: int
    level: str = "reminder"


def _overdue_level(days_overdue: int) -> str:
    if days_overdue > 30:
        return "escalate"
    if days_overdue > 14:
        return "chase"
    return "reminder"


class RecalibrationDue(NamedTuple):
    standard_code: str
    expires_on: date
    days_left: int
    open_order_code: str | None


def standards_due_for_recalibration(
    store: Store, *, as_of: str, within_days: int = 90
) -> list[RecalibrationDue]:
    """Active standards expiring soon, noting any open order covering them."""
    on = parse_date("as_of", as_of)
    if within_days < 0:
        raise ValidationError("within_days must not be negative")
    rows = store.query_all(
        "SELECT s.code AS standard_code, s.expires_on,"
        " (SELECT o.code FROM standard_orders o WHERE o.standard_id = s.id"
        "  AND o.status IN ('draft', 'sent') ORDER BY o.id LIMIT 1) AS open_order_code"
        " FROM reference_standards s WHERE s.active = 1"
        " AND s.expires_on <= date(?, '+' || ? || ' days')"
        " ORDER BY s.expires_on, s.code",
        (on.isoformat(), within_days),
    )
    return [
        RecalibrationDue(
            standard_code=str(row["standard_code"]),
            expires_on=date.fromisoformat(str(row["expires_on"])),
            days_left=(date.fromisoformat(str(row["expires_on"])) - on).days,
            open_order_code=row["open_order_code"],
        )
        for row in rows
    ]


def overdue_orders(store: Store, *, as_of: str) -> list[OverdueOrder]:
    """Sent orders past their expected return date, worst first."""
    on = parse_date("as_of", as_of)
    overdue: list[OverdueOrder] = []
    for order in list_orders(store, status="sent"):
        if order.expected_on is None or order.expected_on >= on:
            continue
        days = (on - order.expected_on).days
        overdue.append(
            OverdueOrder(
                order_code=order.code,
                standard_code=get_standard(store, order.standard_id).code,
                vendor=order.vendor,
                expected_on=order.expected_on,
                days_overdue=days,
                level=_overdue_level(days),
            )
        )
    return sorted(overdue, key=lambda entry: -entry.days_overdue)
