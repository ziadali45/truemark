"""Promise renegotiation: limits, history and refusals."""

import pytest

from helpers import ACTOR
from test_dunning_promises import issued_promise
from truemark.dunning_promises import (
    MAX_EXTENSION_DAYS,
    MAX_RENEGOTIATIONS,
    escalation_paused,
    get_promise,
    renegotiate_promise,
    renegotiation_history,
    resolve_promise,
)
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.store import Store


def _promise(store: Store, number: str = "INV-R1") -> tuple[int, int, int]:
    return issued_promise(store, number)


def _move(
    store: Store,
    promise_id: int,
    new_on: str,
    on: str = "2026-12-15",
    reason: str = "customer asked for more time",
    amount: int | None = None,
) -> object:
    fields = {"actor": ACTOR, "promise_id": promise_id, "new_promised_on": new_on}
    return renegotiate_promise(
        store, renegotiated_on=on, reason=reason, amount_cents=amount, **fields
    )


def test_renegotiation_moves_date_and_keeps_history(store: Store) -> None:
    invoice_id, promise_id, balance = _promise(store)
    moved = _move(store, promise_id, "2027-01-05")
    assert moved.promised_on.isoformat() == "2027-01-05"  # type: ignore[attr-defined]
    assert moved.amount_cents == balance  # type: ignore[attr-defined]
    assert get_promise(store, promise_id).promised_on.isoformat() == "2027-01-05"
    assert escalation_paused(store, invoice_id, as_of="2026-12-25")
    history = renegotiation_history(store, invoice_id)
    assert len(history) == 1
    entry = history[0]
    assert entry.old_promised_on.isoformat() == "2026-12-20"
    assert entry.new_promised_on.isoformat() == "2027-01-05"
    assert entry.reason == "customer asked for more time"
    assert entry.renegotiated_by == ACTOR


def test_renegotiation_amount_change_and_forward_move(store: Store) -> None:
    _invoice_id, promise_id, balance = _promise(store, "INV-R2")
    moved = _move(
        store, promise_id, "2026-12-18", reason="paying sooner, in part", amount=balance - 100
    )
    assert moved.amount_cents == balance - 100  # type: ignore[attr-defined]
    with pytest.raises(ValidationError, match="exceeds invoice balance"):
        _move(
            store, promise_id, "2026-12-19", on="2026-12-16", reason="too much", amount=balance + 1
        )


def test_renegotiation_limits_refuse(store: Store) -> None:
    _invoice_id, promise_id, _balance = _promise(store, "INV-R3")
    assert MAX_EXTENSION_DAYS == 60 and MAX_RENEGOTIATIONS == 3
    with pytest.raises(BlockedError, match="more than 60 days"):
        _move(store, promise_id, "2027-03-01")
    _move(store, promise_id, "2027-01-10")
    _move(store, promise_id, "2027-01-20", on="2027-01-05")
    _move(store, promise_id, "2027-02-01", on="2027-01-15")
    with pytest.raises(BlockedError, match="already renegotiated 3 times"):
        _move(store, promise_id, "2027-02-10", on="2027-01-20")


def test_renegotiation_refusals(store: Store) -> None:
    invoice_id, promise_id, _balance = _promise(store, "INV-R4")
    with pytest.raises(NotFoundError, match="does not exist"):
        _move(store, 9999, "2027-01-05")
    with pytest.raises(ValidationError, match="reason"):
        _move(store, promise_id, "2027-01-05", reason="  ")
    with pytest.raises(ValidationError, match="must not precede renegotiated_on"):
        _move(store, promise_id, "2026-12-14")
    with pytest.raises(ValidationError, match="neither date nor amount"):
        _move(store, promise_id, "2026-12-20")
    with pytest.raises(ValidationError, match="must not precede recorded_on"):
        _move(store, promise_id, "2026-12-20", on="2026-12-09")
    resolve_promise(
        store, actor=ACTOR, promise_id=promise_id, outcome="cancelled", resolved_on="2026-12-16"
    )
    with pytest.raises(ConflictError, match="already cancelled"):
        _move(store, promise_id, "2027-01-05", on="2026-12-17")
    assert renegotiation_history(store, invoice_id) == []
