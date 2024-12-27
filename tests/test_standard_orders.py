"""External standard recalibration orders."""

from datetime import date

import pytest

from helpers import ACTOR, make_standard
from truemark.errors import BlockedError
from truemark.standard_orders import OrderStatus, create_order, list_orders
from truemark.standard_orders_receive import (
    cancel_order,
    overdue_orders,
    receive_order,
    send_order,
    standards_due_for_recalibration,
)
from truemark.standards import get_standard
from truemark.store import Store


def make_order(store: Store, standard_id: int, code: str = "SO-1") -> int:
    order = create_order(
        store,
        actor=ACTOR,
        code=code,
        standard_id=standard_id,
        vendor="National Metrology",
        ordered_on="2027-05-01",
        expected_on="2027-05-20",
        cost_cents=45000,
    )
    return order.id


def test_order_round_trip_renews_standard(store: Store) -> None:
    standard = make_standard(store)
    order_id = make_order(store, standard.id)
    with pytest.raises(BlockedError):
        make_order(store, standard.id, code="SO-2")
    send_order(store, actor=ACTOR, order_id=order_id, sent_on="2027-05-03")
    overdue = overdue_orders(store, as_of="2027-05-25")
    assert [(entry.order_code, entry.days_overdue) for entry in overdue] == [("SO-1", 5)]
    assert overdue[0].level == "reminder"
    assert overdue[0].vendor == "National Metrology"
    received = receive_order(
        store,
        actor=ACTOR,
        order_id=order_id,
        received_on="2027-05-26",
        calibrated_on="2027-05-24",
        expires_on="2028-05-24",
        traceability_ref="NMI-CERT-2027-9",
    )
    assert received.status is OrderStatus.RECEIVED
    renewed = get_standard(store, standard.id)
    assert renewed.calibrated_on == date(2027, 5, 24)
    assert renewed.expires_on == date(2028, 5, 24)
    assert renewed.traceability_ref == "NMI-CERT-2027-9"
    assert [entry.code for entry in list_orders(store, status="received")] == ["SO-1"]
    due = standards_due_for_recalibration(store, as_of="2028-04-01", within_days=90)
    assert [(e.standard_code, e.open_order_code, e.days_left) for e in due] == [
        (standard.code, None, 53)
    ]


def test_cancel_order(store: Store) -> None:
    standard = make_standard(store)
    cancelled = cancel_order(store, actor=ACTOR, order_id=make_order(store, standard.id, "SO-9"))
    assert cancelled.status is OrderStatus.CANCELLED
