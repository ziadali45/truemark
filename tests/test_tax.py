"""Sales tax snapshot on issued invoices."""

from decimal import Decimal

from helpers import ACTOR
from test_credit import draft_invoice
from truemark.billing import transition_invoice
from truemark.payments import invoice_balance
from truemark.specs import InvoiceStatus
from truemark.store import Store
from truemark.tax import compute_tax_cents, set_tax_rate, tax_rate, tax_report


def test_tax_snapshot_and_report(store: Store) -> None:
    assert tax_rate(store) == Decimal(0)
    set_tax_rate(store, actor=ACTOR, rate_pct="14")
    _customer_id, invoice_id = draft_invoice(store, "INV-T1")
    fields = {"actor": ACTOR, "invoice_id": invoice_id, "target": InvoiceStatus.ISSUED}
    issued = transition_invoice(store, on="2026-12-01", **fields)
    assert issued.subtotal_cents == 15000
    assert issued.tax_cents == 2100
    assert issued.total_cents == 17100
    assert issued.tax_rate_pct == Decimal("14")
    assert invoice_balance(store, invoice_id).balance_cents == 17100
    set_tax_rate(store, actor=ACTOR, rate_pct="20")
    report = tax_report(store, start="2026-12-01", end="2026-12-31")
    assert [(row.period, row.tax_cents, row.total_cents) for row in report] == [
        ("2026-12", 2100, 17100)
    ]


def test_compute_tax_rounds_half_up() -> None:
    assert compute_tax_cents(105, Decimal("10")) == 11
    assert compute_tax_cents(104, Decimal("10")) == 10
    assert compute_tax_cents(0, Decimal("14")) == 0
