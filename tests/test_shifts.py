"""Shift handover logs: carry-over, acknowledgement, overdue."""

import pytest

from truemark.branches import create_branch
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError, ValidationError
from truemark.shifts import add_item, create_handover, list_handovers, list_items
from truemark.shifts_lifecycle import acknowledge_handover, close_handover, resolve_item
from truemark.shifts_report import handover_summary, overdue_handovers
from truemark.store import Store


def _branch(store: Store) -> int:
    return create_branch(store, actor="alice", code="MAIN", name="Main lab").id


def _handover(store: Store, branch_id: int, code: str = "HO-1", day: str = "2026-12-20"):
    return create_handover(
        store,
        actor="alice",
        code=code,
        branch_id=branch_id,
        shift_date=day,
        shift_kind="day",
        outgoing_lead="alice",
        incoming_lead="bob",
        summary="Quiet shift",
    )


def test_create_acknowledge_close(store: Store) -> None:
    handover = _handover(store, _branch(store))
    assert handover.status == "open"
    with pytest.raises(BlockedError, match="only incoming lead"):
        acknowledge_handover(
            store, actor="alice", handover_id=handover.id, acknowledged_on="2026-12-20"
        )
    acked = acknowledge_handover(
        store, actor="bob", handover_id=handover.id, acknowledged_on="2026-12-20"
    )
    assert acked.status == "acknowledged"
    assert acked.acknowledged_by == "bob"
    closed = close_handover(store, actor="bob", handover_id=handover.id, closed_on="2026-12-21")
    assert closed.status == "closed"
    with pytest.raises(InvalidTransitionError):
        close_handover(store, actor="bob", handover_id=handover.id, closed_on="2026-12-22")


def test_create_validation(store: Store) -> None:
    branch_id = _branch(store)
    _handover(store, branch_id)
    with pytest.raises(ConflictError, match="already covers"):
        _handover(store, branch_id, code="HO-2")
    with pytest.raises(ValidationError, match="must differ"):
        create_handover(
            store,
            actor="alice",
            code="HO-3",
            branch_id=branch_id,
            shift_date="2026-12-21",
            shift_kind="day",
            outgoing_lead="alice",
            incoming_lead="alice",
        )
    with pytest.raises(ValidationError, match="shift_kind"):
        create_handover(
            store,
            actor="alice",
            code="HO-4",
            branch_id=branch_id,
            shift_date="2026-12-21",
            shift_kind="swing",
            outgoing_lead="alice",
            incoming_lead="bob",
        )
    assert [row.code for row in list_handovers(store, branch_id=branch_id)] == ["HO-1"]
    with pytest.raises(ValidationError, match="unknown handover status"):
        list_handovers(store, status="pending")


def test_items_carry_over_and_resolve(store: Store) -> None:
    branch_id = _branch(store)
    first = _handover(store, branch_id)
    critical = add_item(
        store,
        actor="alice",
        handover_id=first.id,
        title="Chamber alarm",
        detail="Check logger",
        priority="critical",
    )
    add_item(store, actor="alice", handover_id=first.id, title="Restock gloves")
    acknowledge_handover(store, actor="bob", handover_id=first.id, acknowledged_on="2026-12-20")
    with pytest.raises(BlockedError, match="open critical"):
        close_handover(store, actor="bob", handover_id=first.id, closed_on="2026-12-20")
    second = create_handover(
        store,
        actor="bob",
        code="HO-2",
        branch_id=branch_id,
        shift_date="2026-12-21",
        shift_kind="day",
        outgoing_lead="bob",
        incoming_lead="carol",
        carry_from_id=first.id,
    )
    carried = list_items(store, second.id)
    assert [item.title for item in carried] == ["Chamber alarm", "Restock gloves"]
    assert carried[0].carried_from_item_id == critical.id
    assert [item.status for item in list_items(store, first.id)] == ["carried", "carried"]
    resolved = resolve_item(
        store,
        actor="carol",
        item_id=carried[0].id,
        resolved_on="2026-12-21",
        resolution="Logger replaced",
    )
    assert resolved.status == "resolved"
    with pytest.raises(BlockedError, match="not open"):
        resolve_item(store, actor="carol", item_id=carried[0].id, resolved_on="2026-12-21")


def test_overdue_and_summary(store: Store) -> None:
    branch_id = _branch(store)
    stale = _handover(store, branch_id)
    add_item(store, actor="alice", handover_id=stale.id, title="Pump noise", priority="high")
    fresh = create_handover(
        store,
        actor="alice",
        code="HO-9",
        branch_id=branch_id,
        shift_date="2026-12-23",
        shift_kind="night",
        outgoing_lead="alice",
        incoming_lead="bob",
    )
    acknowledge_handover(store, actor="bob", handover_id=fresh.id, acknowledged_on="2026-12-23")
    overdue = overdue_handovers(store, as_of="2026-12-23")
    assert [(row.code, row.days_overdue, row.open_items) for row in overdue] == [("HO-1", 3, 1)]
    summary = handover_summary(store)
    assert len(summary) == 1
    assert summary[0].branch_code == "MAIN"
    assert summary[0].unacknowledged == 1
    assert summary[0].acknowledged == 1
    assert summary[0].open_items == 1
