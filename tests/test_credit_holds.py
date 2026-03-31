"""Customer credit holds: manual placement, release, job block."""

import pytest

from helpers import ACTOR, make_customer, make_instrument
from test_credit import draft_invoice
from truemark.billing import transition_invoice
from truemark.credit_holds import (
    CreditHold,
    active_hold,
    get_hold,
    level4_invoices,
    list_holds,
    place_hold,
    release_hold,
    require_no_credit_hold,
    sweep_holds,
)
from truemark.dunning import record_reminder
from truemark.dunning_promises import record_promise
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.jobs import create_job
from truemark.payments import invoice_balance, record_payment
from truemark.specs import InvoiceStatus
from truemark.store import Store


def _place(store: Store, customer_id: int, reason: str, on: str, **extra: object) -> CreditHold:
    fields = {"actor": ACTOR, "customer_id": customer_id, "reason": reason, "placed_on": on}
    return place_hold(store, **fields, **extra)  # type: ignore[arg-type]


def _release(store: Store, hold_id: int, reason: str, on: str, **extra: object) -> CreditHold:
    fields = {"actor": ACTOR, "hold_id": hold_id, "reason": reason, "released_on": on}
    return release_hold(store, **fields, **extra)  # type: ignore[arg-type]


def test_manual_hold_blocks_new_jobs_until_released(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    hold = _place(store, customer.id, "dispute", "2026-12-20")
    assert hold.status == "active" and hold.source == "manual"
    assert active_hold(store, customer.id) == hold
    with pytest.raises(BlockedError, match="credit hold"):
        require_no_credit_hold(store, customer.id)
    with pytest.raises(BlockedError, match="credit hold"):
        create_job(
            store,
            actor=ACTOR,
            code="JOB-HELD",
            instrument_id=instrument.id,
            received_on="2026-12-21",
        )
    released = _release(store, hold.id, "dispute settled", "2026-12-22")
    assert released.status == "released" and released.release_reason == "dispute settled"
    assert active_hold(store, customer.id) is None
    job = create_job(
        store, actor=ACTOR, code="JOB-FREE", instrument_id=instrument.id, received_on="2026-12-22"
    )
    assert job.code == "JOB-FREE"
    assert [row.id for row in list_holds(store, customer.id)] == [hold.id]


def test_hold_placement_refusals(store: Store) -> None:
    customer = make_customer(store)
    _other_id, invoice_id = draft_invoice(store, "INV-H1")
    with pytest.raises(ValidationError, match="reason"):
        _place(store, customer.id, " ", "2026-12-20")
    with pytest.raises(ValidationError, match="is not"):
        _place(store, customer.id, "wrong invoice", "2026-12-20", invoice_id=invoice_id)
    with pytest.raises(ValidationError, match="is not"):
        _place(store, customer.id, "ghost invoice", "2026-12-20", invoice_id=9999)
    hold = _place(store, customer.id, "late payer", "2026-12-20")
    with pytest.raises(ConflictError, match="already has an active"):
        _place(store, customer.id, "again", "2026-12-21")
    with pytest.raises(ValidationError, match="must not precede placed_on"):
        _release(store, hold.id, "early", "2026-12-19")
    _release(store, hold.id, "paid", "2026-12-23")
    with pytest.raises(ConflictError, match="already released"):
        _release(store, hold.id, "again", "2026-12-24")
    with pytest.raises(NotFoundError, match="does not exist"):
        get_hold(store, 9999)
    second = _place(store, customer.id, "relapsed", "2026-12-25")
    assert [row.status for row in list_holds(store, customer.id)] == ["released", "active"]
    assert second.id != hold.id


def _level4_invoice(store: Store, number: str) -> tuple[int, int]:
    customer_id, invoice_id = draft_invoice(store, number)
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice_id, target=InvoiceStatus.ISSUED, on="2026-11-01"
    )
    for level in (1, 2, 3, 4):
        record_reminder(
            store, actor=ACTOR, invoice_id=invoice_id, level=level, sent_on="2027-01-30"
        )
    return customer_id, invoice_id


def test_sweep_places_at_level4_and_releases_when_paid(store: Store) -> None:
    customer_id, invoice_id = _level4_invoice(store, "INV-H2")
    early = sweep_holds(store, actor=ACTOR, as_of="2027-01-29")
    assert early.placed == () and early.released == ()
    assert level4_invoices(store, as_of="2027-01-30")[0].days_overdue == 60
    swept = sweep_holds(store, actor=ACTOR, as_of="2027-01-30")
    assert len(swept.placed) == 1 and swept.released == ()
    hold = swept.placed[0]
    assert hold.source == "level4" and hold.invoice_id == invoice_id
    again = sweep_holds(store, actor=ACTOR, as_of="2027-01-31")
    assert again.placed == () and again.released == ()
    with pytest.raises(BlockedError, match="still qualifies"):
        _release(store, hold.id, "please", "2027-02-01")
    balance = invoice_balance(store, invoice_id).balance_cents
    payment = {"actor": ACTOR, "invoice_id": invoice_id, "amount_cents": balance}
    record_payment(store, method="bank_transfer", received_on="2027-02-02", **payment)
    freed = sweep_holds(store, actor=ACTOR, as_of="2027-02-03")
    assert [row.id for row in freed.released] == [hold.id]
    assert active_hold(store, customer_id) is None


def test_sweep_respects_pending_promise_and_manual_holds(store: Store) -> None:
    customer_id, invoice_id = _level4_invoice(store, "INV-H3")
    balance = invoice_balance(store, invoice_id).balance_cents
    record_promise(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        promised_on="2027-02-15",
        amount_cents=balance,
        recorded_on="2027-01-30",
    )
    assert sweep_holds(store, actor=ACTOR, as_of="2027-02-01").placed == ()
    manual = _place(store, customer_id, "watch", "2027-02-02")
    swept = sweep_holds(store, actor=ACTOR, as_of="2027-02-20")
    assert swept.placed == () and swept.released == ()
    assert active_hold(store, customer_id) == manual
    forced = _release(store, manual.id, "director override", "2027-02-21", force=True)
    assert forced.status == "released"
    assert len(sweep_holds(store, actor=ACTOR, as_of="2027-02-22").placed) == 1
