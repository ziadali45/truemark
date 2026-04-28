"""Standard order guard paths and overdue levels."""

import pytest

from helpers import ACTOR
from test_standard_orders import make_order
from truemark import standard_orders_receive as sor
from truemark.errors import BlockedError, ValidationError
from truemark.specs import ReferenceStandard
from truemark.store import Store


def test_order_guard_paths(store: Store, standard: ReferenceStandard) -> None:
    order_id = make_order(store, standard.id, code="SO-G1")
    receive = {
        "actor": ACTOR,
        "order_id": order_id,
        "received_on": "2027-05-26",
        "calibrated_on": "2027-05-24",
        "expires_on": "2028-05-24",
        "traceability_ref": "REF-1",
    }
    with pytest.raises(BlockedError):
        sor.receive_order(store, **receive)
    with pytest.raises(ValidationError):
        sor.send_order(store, actor=ACTOR, order_id=order_id, sent_on="2027-04-01")
    sor.send_order(store, actor=ACTOR, order_id=order_id, sent_on="2027-05-03")
    with pytest.raises(BlockedError):
        sor.send_order(store, actor=ACTOR, order_id=order_id, sent_on="2027-05-04")
    with pytest.raises(ValidationError):
        sor.receive_order(store, **{**receive, "expires_on": "2027-05-24"})
    with pytest.raises(ValidationError):
        sor.receive_order(store, **{**receive, "received_on": "2027-05-01"})
    with pytest.raises(ValidationError):
        sor.receive_order(store, **{**receive, "calibrated_on": "2027-05-27"})
    assert {e.level for e in sor.overdue_orders(store, as_of="2027-07-01")} == {"escalate"}
    assert {e.level for e in sor.overdue_orders(store, as_of="2027-06-10")} == {"chase"}
    sor.receive_order(store, **receive)
    with pytest.raises(BlockedError):
        sor.cancel_order(store, actor=ACTOR, order_id=order_id)
    with pytest.raises(ValidationError):
        sor.standards_due_for_recalibration(store, as_of="2027-06-01", within_days=-1)
