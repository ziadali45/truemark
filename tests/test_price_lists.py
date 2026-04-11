"""Versioned price lists: draft, activate, resolve."""

from datetime import date

import pytest

from helpers import ACTOR
from test_procedures import make_procedure
from truemark import price_activation as activation
from truemark.errors import BlockedError, ValidationError
from truemark.price_lists import create_price_list, list_price_lists, price_items, set_price
from truemark.procedures import set_procedure_price
from truemark.store import Store


def test_price_list_flow(store: Store) -> None:
    procedure = make_procedure(store)
    set_procedure_price(store, actor=ACTOR, procedure_id=procedure.id, price_cents=10000)
    draft = create_price_list(
        store, actor=ACTOR, code="PL-2027", name="2027 list", effective_from="2027-01-01"
    )
    assert draft.status == "draft"
    with pytest.raises(BlockedError):
        activation.activate_price_list(store, actor=ACTOR, price_list_id=draft.id)
    item = set_price(
        store, actor=ACTOR, price_list_id=draft.id, procedure_id=procedure.id, price_cents=12500
    )
    assert item.price_cents == 12500
    updated = set_price(
        store, actor=ACTOR, price_list_id=draft.id, procedure_id=procedure.id, price_cents=13000
    )
    assert updated.id == item.id and updated.price_cents == 13000
    assert len(price_items(store, draft.id)) == 1
    changes = activation.price_changes(store, draft.id)
    assert changes[0].price_cents == 3000
    before = activation.resolve_price(store, procedure.id, on=date(2026, 12, 31))
    assert before.price_cents == 10000 and before.source == "procedure"
    active = activation.activate_price_list(store, actor=ACTOR, price_list_id=draft.id)
    assert active.status == "active"
    resolved = activation.resolve_price(store, procedure.id, on=date(2027, 6, 1))
    assert resolved.price_cents == 13000 and resolved.price_list_code == "PL-2027"
    with pytest.raises(BlockedError):
        set_price(
            store,
            actor=ACTOR,
            price_list_id=draft.id,
            procedure_id=procedure.id,
            price_cents=1,
        )
    successor = create_price_list(
        store, actor=ACTOR, code="PL-2028", name="2028 list", effective_from="2028-01-01"
    )
    set_price(
        store,
        actor=ACTOR,
        price_list_id=successor.id,
        procedure_id=procedure.id,
        price_cents=14000,
    )
    activation.activate_price_list(store, actor=ACTOR, price_list_id=successor.id)
    assert [row.code for row in list_price_lists(store, status="retired")] == ["PL-2027"]
    assert activation.resolve_price(store, procedure.id, on=date(2028, 2, 1)).price_cents == 14000
    retired = activation.retire_price_list(store, actor=ACTOR, price_list_id=successor.id)
    assert retired.status == "retired"
    with pytest.raises(BlockedError):
        activation.retire_price_list(store, actor=ACTOR, price_list_id=successor.id)


def test_price_list_validation(store: Store) -> None:
    with pytest.raises(ValidationError):
        create_price_list(
            store,
            actor=ACTOR,
            code="PL-X",
            name="Bad",
            effective_from="2027-06-01",
            effective_to="2027-01-01",
        )
