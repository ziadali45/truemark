"""Inter-branch transfer lifecycle for standards and instruments."""

import pytest

from helpers import ACTOR, make_customer, make_instrument
from truemark.branches import create_branch
from truemark.branches_assign import assign_standard_branch
from truemark.branches_transfers import (
    BranchTransfer,
    dispatch_transfer,
    get_transfer,
    receive_transfer,
)
from truemark.custody import custody_history
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.specs import ReferenceStandard
from truemark.store import Store


def _two_branches(store: Store) -> tuple[int, int]:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX-1", name="Alexandria")
    return cairo.id, alex.id


def _send(store: Store, code: str, origin: int, dest: int, **kwargs: object) -> BranchTransfer:
    return dispatch_transfer(
        store,
        actor=ACTOR,
        code=code,
        from_branch_id=origin,
        to_branch_id=dest,
        dispatched_on=str(kwargs.pop("dispatched_on", "2026-12-20")),
        **kwargs,  # type: ignore[arg-type]
    )


def _standard_branch(store: Store, standard_id: int) -> int:
    row = store.query_one("SELECT branch_id FROM reference_standards WHERE id = ?", (standard_id,))
    if row is None or row["branch_id"] is None:
        raise AssertionError("standard has no branch")
    return int(row["branch_id"])


def test_standard_transfer_moves_branch_on_receipt(
    store: Store, standard: ReferenceStandard
) -> None:
    cairo_id, alex_id = _two_branches(store)
    assign_standard_branch(store, actor=ACTOR, standard_id=standard.id, branch_id=cairo_id)
    transfer = _send(
        store, "TR-1", cairo_id, alex_id, standard_id=standard.id, expected_on="2026-12-22"
    )
    assert transfer.status == "in_transit"
    assert _standard_branch(store, standard.id) == cairo_id
    received = receive_transfer(
        store, actor="bob", transfer_id=transfer.id, received_on="2026-12-22", condition="worn"
    )
    assert (received.status, received.received_by) == ("received", "bob")
    assert received.condition_on_receipt == "worn"
    assert _standard_branch(store, standard.id) == alex_id
    with pytest.raises(InvalidTransitionError):
        receive_transfer(store, actor=ACTOR, transfer_id=transfer.id, received_on="2026-12-23")


def test_second_open_transfer_refused(store: Store, standard: ReferenceStandard) -> None:
    cairo_id, alex_id = _two_branches(store)
    _send(store, "TR-1", cairo_id, alex_id, standard_id=standard.id)
    with pytest.raises(BlockedError, match="already in transit"):
        _send(store, "TR-2", cairo_id, alex_id, standard_id=standard.id, dispatched_on="2026-12-21")


def test_instrument_transfer_records_custody_at_destination(store: Store) -> None:
    cairo_id, alex_id = _two_branches(store)
    instrument = make_instrument(store, make_customer(store).id)
    transfer = _send(store, "TR-9", cairo_id, alex_id, instrument_id=instrument.id)
    receive_transfer(store, actor=ACTOR, transfer_id=transfer.id, received_on="2026-12-21")
    events = custody_history(store, instrument.id)
    assert len(events) == 1
    assert events[0].event_type.value == "transfer"
    assert events[0].location == "ALX-1"
    assert get_transfer(store, transfer.id).entity_kind == "instrument"


def test_transfer_validation(store: Store, standard: ReferenceStandard) -> None:
    cairo_id, alex_id = _two_branches(store)
    with pytest.raises(ValidationError, match="exactly one"):
        _send(store, "TR-1", cairo_id, alex_id)
    with pytest.raises(ValidationError, match="must differ"):
        _send(store, "TR-1", cairo_id, cairo_id, standard_id=standard.id)
    with pytest.raises(ValidationError, match="expected_on is before"):
        _send(store, "TR-1", cairo_id, alex_id, standard_id=standard.id, expected_on="2026-12-19")
    transfer = _send(store, "TR-1", cairo_id, alex_id, standard_id=standard.id)
    with pytest.raises(ValidationError, match="received_on is before"):
        receive_transfer(store, actor=ACTOR, transfer_id=transfer.id, received_on="2026-12-19")
