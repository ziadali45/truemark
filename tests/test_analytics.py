"""Actor activity and quote conversion analytics."""

from helpers import ACTOR, make_customer, make_instrument
from truemark.analytics import actor_activity, quote_conversion
from truemark.quotations import QuotationStatus, create_quotation
from truemark.quotations_accept import transition_quotation
from truemark.quotations_lines import add_quote_line
from truemark.store import Store


def test_actor_activity_and_conversion(store: Store) -> None:
    customer = make_customer(store, code="CUST-A1")
    instrument = make_instrument(store, customer.id, code="INST-A1")
    quote = create_quotation(
        store,
        actor=ACTOR,
        code="Q-A1",
        customer_id=customer.id,
        issued_on="2026-12-01",
        valid_until="2026-12-31",
    )
    line = {"actor": ACTOR, "quotation_id": quote.id, "instrument_id": instrument.id}
    add_quote_line(store, description="calibration", unit_price_cents=12000, **line)
    fields = {"actor": ACTOR, "quotation_id": quote.id}
    transition_quotation(store, target=QuotationStatus.SENT, **fields)
    transition_quotation(store, target=QuotationStatus.DECLINED, **fields)
    rows = quote_conversion(store, start="2026-12-01", end="2026-12-31")
    assert len(rows) == 1
    assert rows[0].quoted == 1
    assert rows[0].declined == 1
    assert rows[0].conversion_pct == 0.0
    assert rows[0].quoted_cents == 12000
    activity = actor_activity(store, start="2000-01-01", end="2100-01-01")
    assert activity
    assert activity[0].actor == ACTOR
    assert activity[0].actions >= 4
    assert activity[0].top_action
