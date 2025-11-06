"""Dunning schedule and effectiveness report."""

from helpers import ACTOR
from test_credit import draft_invoice
from truemark.billing import transition_invoice
from truemark.dunning import record_reminder
from truemark.dunning_report import effectiveness, invoice_schedule
from truemark.payments import record_payment
from truemark.specs import InvoiceStatus
from truemark.store import Store


def test_schedule_and_effectiveness(store: Store) -> None:
    _customer_id, invoice_id = draft_invoice(store, "INV-E1")
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice_id, target=InvoiceStatus.ISSUED, on="2026-11-01"
    )
    schedule = invoice_schedule(store, invoice_id)
    assert [entry.level for entry in schedule] == [1, 2, 3, 4]
    assert schedule[0].send_on.isoformat() == "2026-12-02"
    record_reminder(store, actor=ACTOR, invoice_id=invoice_id, level=1, sent_on="2026-12-02")
    pay = {"actor": ACTOR, "invoice_id": invoice_id, "amount_cents": 500}
    record_payment(store, method="bank_transfer", received_on="2026-12-10", **pay)
    rows = effectiveness(store)
    assert [(r.level, r.responded, r.response_percent) for r in rows] == [(1, 1, 100.0)]
    assert rows[0].collected_cents == 500
    assert effectiveness(store, window_days=3)[0].responded == 0
    assert invoice_schedule(store, invoice_id)[0].already_sent
