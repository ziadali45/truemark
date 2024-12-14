"""Exports for quotations, payments, actors, environment and custody."""

from helpers import ACTOR, make_customer, make_instrument
from test_payments import issued_invoice, pay_partly_and_credit
from truemark.export_more import export_payments, export_quotations
from truemark.quotations import create_quotation
from truemark.quotations_lines import add_quote_line
from truemark.store import Store


def test_export_quotations_and_payments(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    quote = create_quotation(
        store,
        actor=ACTOR,
        code="Q-1",
        customer_id=customer.id,
        issued_on="2026-12-10",
        valid_until="2026-12-31",
    )
    add_quote_line(
        store,
        actor=ACTOR,
        quotation_id=quote.id,
        instrument_id=instrument.id,
        unit_price_cents=15000,
    )
    result = export_quotations(store, file_format="json")
    assert result.rows == 1
    assert result.data[0]["code"] == "Q-1"
    assert result.data[0]["unit_price_cents"] == 15000

    invoice_id = issued_invoice(store)
    pay_partly_and_credit(store, invoice_id)
    ledger = export_payments(store, file_format="json")
    assert [(row["kind"], row["amount_cents"]) for row in ledger.data] == [
        ("payment", 5000),
        ("credit_note", 2000),
    ]
