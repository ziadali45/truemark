"""Price escalation clauses: cap, preview, apply, refusals."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_contract, make_customer
from test_procedures import make_procedure
from truemark.contracts import ContractStatus
from truemark.contracts_items import transition_contract
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.price_activation import activate_price_list, retire_price_list
from truemark.price_escalation import (
    applied_percent,
    apply_escalation,
    create_clause,
    escalated_cents,
    get_clause,
    list_clauses,
    preview_escalation,
    retire_clause,
)
from truemark.price_lists import create_price_list, price_items, set_price
from truemark.store import Store


def make_clause(store: Store, percent: str = "8", cap: str | None = "5") -> int:
    contract = make_contract(store, make_customer(store).id)
    clause = create_clause(
        store,
        actor=ACTOR,
        code="ESC-1",
        contract_id=contract.id,
        index_name="CPI services",
        percent=percent,
        cap_percent=cap,
        effective_on="2027-01-01",
    )
    return clause.id


def make_draft(store: Store, cents: int = 10000) -> int:
    procedure = make_procedure(store)
    draft = create_price_list(
        store, actor=ACTOR, code="PL-ESC", name="Escalation draft", effective_from="2027-01-01"
    )
    set_price(
        store, actor=ACTOR, price_list_id=draft.id, procedure_id=procedure.id, price_cents=cents
    )
    return draft.id


def test_cap_collars_percent_both_ways(store: Store) -> None:
    clause = get_clause(store, make_clause(store))
    assert applied_percent(clause) == Decimal("5")
    assert escalated_cents(10000, Decimal("5")) == 10500
    assert escalated_cents(9999, Decimal("5")) == 10499
    assert escalated_cents(10000, Decimal("-5")) == 9500


def test_preview_does_not_mutate(store: Store) -> None:
    clause_id = make_clause(store)
    draft_id = make_draft(store)
    rows = preview_escalation(store, clause_id=clause_id, price_list_id=draft_id)
    assert len(rows) == 1
    assert (rows[0].old_price_cents, rows[0].new_price_cents) == (10000, 10500)
    assert rows[0].capped is True
    assert price_items(store, draft_id)[0].price_cents == 10000


def test_apply_moves_draft_and_snapshots(store: Store) -> None:
    clause_id = make_clause(store)
    draft_id = make_draft(store)
    applied = apply_escalation(
        store, actor=ACTOR, clause_id=clause_id, price_list_id=draft_id, applied_on="2027-01-15"
    )
    assert applied.applied_percent == Decimal("5") and applied.item_count == 1
    assert (applied.total_before_cents, applied.total_after_cents) == (10000, 10500)
    assert price_items(store, draft_id)[0].price_cents == 10500
    entries = store.list_audit(entity_type="price_list", entity_id=draft_id)
    assert "escalation_clause.apply" in [entry.action for entry in entries]
    with pytest.raises(BlockedError, match="already applied"):
        apply_escalation(
            store, actor=ACTOR, clause_id=clause_id, price_list_id=draft_id, applied_on="2027-02-01"
        )


def test_uncapped_clause_applies_full_percent(store: Store) -> None:
    clause_id = make_clause(store, percent="3.5", cap=None)
    draft_id = make_draft(store, cents=20000)
    rows = preview_escalation(store, clause_id=clause_id, price_list_id=draft_id)
    assert rows[0].new_price_cents == 20700
    assert rows[0].capped is False
    assert [row.code for row in list_clauses(store, status="active")] == ["ESC-1"]


def test_clause_creation_refusals(store: Store) -> None:
    contract = make_contract(store, make_customer(store).id)
    base = {
        "actor": ACTOR,
        "code": "ESC-X",
        "contract_id": contract.id,
        "index_name": "CPI",
        "effective_on": "2027-01-01",
    }
    with pytest.raises(ValidationError, match="must not be zero"):
        create_clause(store, percent="0", **base)
    with pytest.raises(ValidationError, match="above -50"):
        create_clause(store, percent="-60", **base)
    with pytest.raises(ValidationError, match="cap_percent must be above 0"):
        create_clause(store, percent="4", cap_percent="0", **base)
    with pytest.raises(ValidationError, match="outside contract"):
        create_clause(store, percent="4", **{**base, "effective_on": "2029-01-01"})
    cancelled = ContractStatus.CANCELLED
    transition_contract(store, actor=ACTOR, contract_id=contract.id, target=cancelled)
    with pytest.raises(BlockedError, match="no new clauses"):
        create_clause(store, percent="4", **base)


def test_apply_and_preview_refusals(store: Store) -> None:
    clause_id = make_clause(store)
    draft_id = make_draft(store)
    with pytest.raises(ValidationError, match="before clause"):
        apply_escalation(
            store, actor=ACTOR, clause_id=clause_id, price_list_id=draft_id, applied_on="2026-12-01"
        )
    activate_price_list(store, actor=ACTOR, price_list_id=draft_id)
    with pytest.raises(BlockedError, match="only draft escalates"):
        apply_escalation(
            store, actor=ACTOR, clause_id=clause_id, price_list_id=draft_id, applied_on="2027-01-15"
        )
    retire_price_list(store, actor=ACTOR, price_list_id=draft_id)
    with pytest.raises(BlockedError, match="is retired"):
        preview_escalation(store, clause_id=clause_id, price_list_id=draft_id)
    empty = create_price_list(
        store, actor=ACTOR, code="PL-EMPTY", name="Empty", effective_from="2027-01-01"
    )
    with pytest.raises(BlockedError, match="no prices to escalate"):
        apply_escalation(
            store, actor=ACTOR, clause_id=clause_id, price_list_id=empty.id, applied_on="2027-01-15"
        )
    retired = retire_clause(store, actor=ACTOR, clause_id=clause_id)
    assert retired.status == "retired"
    with pytest.raises(InvalidTransitionError, match="not active"):
        retire_clause(store, actor=ACTOR, clause_id=clause_id)
    with pytest.raises(BlockedError, match="clause ESC-1 is retired"):
        preview_escalation(store, clause_id=clause_id, price_list_id=empty.id)
    with pytest.raises(ValidationError, match="unknown escalation clause status"):
        list_clauses(store, status="pending")
