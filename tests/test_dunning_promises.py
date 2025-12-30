"""Promise-to-pay recording, resolution and overdue reporting."""

import pytest

from helpers import ACTOR
from test_credit import draft_invoice
from truemark.billing import transition_invoice
from truemark.dunning_promises import (
    escalation_paused,
    list_promises,
    overdue_promises,
    promise_summary,
    record_promise,
    resolve_promise,
)
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.payments import invoice_balance, record_payment
from truemark.specs import InvoiceStatus
from truemark.store import Store


def _issued(store: Store, number: str) -> int:
    _customer_id, invoice_id = draft_invoice(store, number)
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice_id, target=InvoiceStatus.ISSUED, on="2026-11-01"
    )
    return invoice_id


def issued_promise(store: Store, number: str) -> tuple[int, int, int]:
    """Issued invoice with a pending promise for its full balance."""
    invoice_id = _issued(store, number)
    balance = invoice_balance(store, invoice_id).balance_cents
    fields = {"actor": ACTOR, "invoice_id": invoice_id, "amount_cents": balance}
    promise = record_promise(store, promised_on="2026-12-20", recorded_on="2026-12-10", **fields)
    return invoice_id, promise.id, balance


def test_promise_kept_only_when_payment_covers_it(store: Store) -> None:
    invoice_id = _issued(store, "INV-P1")
    balance = invoice_balance(store, invoice_id).balance_cents
    assert balance > 0
    promise = record_promise(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        promised_on="2026-12-20",
        amount_cents=balance,
        recorded_on="2026-12-10",
        note="customer confirmed",
    )
    assert escalation_paused(store, invoice_id, as_of="2026-12-20")
    assert not escalation_paused(store, invoice_id, as_of="2026-12-21")
    with pytest.raises(ConflictError, match="pending promise"):
        record_promise(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            promised_on="2026-12-22",
            amount_cents=1,
            recorded_on="2026-12-11",
        )
    with pytest.raises(BlockedError, match="do not cover"):
        resolve_promise(
            store, actor=ACTOR, promise_id=promise.id, outcome="kept", resolved_on="2026-12-19"
        )
    record_payment(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        amount_cents=balance,
        method="bank_transfer",
        received_on="2026-12-19",
    )
    kept = resolve_promise(
        store, actor=ACTOR, promise_id=promise.id, outcome="kept", resolved_on="2026-12-19"
    )
    assert kept.status == "kept" and kept.resolved_by == ACTOR
    assert [row.status for row in list_promises(store, invoice_id)] == ["kept"]


def test_broken_promise_and_summary(store: Store) -> None:
    invoice_id = _issued(store, "INV-P2")
    with pytest.raises(ValidationError, match="exceeds"):
        record_promise(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            promised_on="2026-12-20",
            amount_cents=10**9,
            recorded_on="2026-12-10",
        )
    promise = record_promise(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        promised_on="2026-12-15",
        amount_cents=100,
        recorded_on="2026-12-10",
    )
    with pytest.raises(BlockedError, match="not broken"):
        resolve_promise(
            store, actor=ACTOR, promise_id=promise.id, outcome="broken", resolved_on="2026-12-15"
        )
    overdue = overdue_promises(store, as_of="2026-12-25")
    assert [(row.number, row.days_late) for row in overdue] == [("INV-P2", 10)]
    resolve_promise(
        store, actor=ACTOR, promise_id=promise.id, outcome="broken", resolved_on="2026-12-25"
    )
    summary = promise_summary(store)
    assert summary["kept_rate_percent"] == 0.0
    counts = summary["counts"]
    assert isinstance(counts, dict) and counts["broken"] == 1
    with pytest.raises(ConflictError, match="already broken"):
        resolve_promise(
            store, actor=ACTOR, promise_id=promise.id, outcome="cancelled", resolved_on="2026-12-26"
        )
