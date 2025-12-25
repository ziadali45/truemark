"""Customer credit holds: manual placement, release, job block."""

import pytest

from helpers import ACTOR, make_customer, make_instrument
from test_credit import draft_invoice
from truemark.credit_holds import (
    active_hold,
    get_hold,
    list_holds,
    place_hold,
    release_hold,
    require_no_credit_hold,
)
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.jobs import create_job
from truemark.store import Store


def test_manual_hold_blocks_new_jobs_until_released(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    hold = place_hold(
        store, actor=ACTOR, customer_id=customer.id, reason="dispute", placed_on="2026-12-20"
    )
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
    released = release_hold(
        store, actor=ACTOR, hold_id=hold.id, reason="dispute settled", released_on="2026-12-22"
    )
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
        place_hold(store, actor=ACTOR, customer_id=customer.id, reason=" ", placed_on="2026-12-20")
    with pytest.raises(ValidationError, match="is not"):
        place_hold(
            store,
            actor=ACTOR,
            customer_id=customer.id,
            reason="wrong invoice",
            placed_on="2026-12-20",
            invoice_id=invoice_id,
        )
    with pytest.raises(ValidationError, match="is not"):
        place_hold(
            store,
            actor=ACTOR,
            customer_id=customer.id,
            reason="ghost invoice",
            placed_on="2026-12-20",
            invoice_id=9999,
        )
    hold = place_hold(
        store, actor=ACTOR, customer_id=customer.id, reason="late payer", placed_on="2026-12-20"
    )
    with pytest.raises(ConflictError, match="already has an active"):
        place_hold(
            store, actor=ACTOR, customer_id=customer.id, reason="again", placed_on="2026-12-21"
        )
    with pytest.raises(ValidationError, match="must not precede placed_on"):
        release_hold(store, actor=ACTOR, hold_id=hold.id, reason="early", released_on="2026-12-19")
    release_hold(store, actor=ACTOR, hold_id=hold.id, reason="paid", released_on="2026-12-23")
    with pytest.raises(ConflictError, match="already released"):
        release_hold(store, actor=ACTOR, hold_id=hold.id, reason="again", released_on="2026-12-24")
    with pytest.raises(ValidationError, match="does not exist"):
        get_hold(store, 9999)
    second = place_hold(
        store, actor=ACTOR, customer_id=customer.id, reason="relapsed", placed_on="2026-12-25"
    )
    assert [row.status for row in list_holds(store, customer.id)] == ["released", "active"]
    assert second.id != hold.id
