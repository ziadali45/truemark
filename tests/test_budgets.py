"""Stored uncertainty budget components per procedure."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.budgets import (
    StoredComponent,
    add_component,
    get_component,
    list_components,
    parse_distribution,
    parse_kind,
    procedure_budget,
    remove_component,
)
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.procedures import create_procedure, set_procedure_active
from truemark.specs import Procedure
from truemark.store import Store
from truemark.uncertainty import ComponentKind, Distribution


def make_procedure(store: Store, code: str = "PROC-CAL") -> Procedure:
    return create_procedure(
        store,
        actor=ACTOR,
        code=code,
        name="Caliper calibration",
        instrument_type="caliper",
        required_competency=3,
    )


def test_parse_kind_and_distribution() -> None:
    assert parse_kind(" TYPE_A ") is ComponentKind.TYPE_A
    assert parse_distribution("Rectangular") is Distribution.RECTANGULAR
    with pytest.raises(ValidationError, match="kind must be"):
        parse_kind("type_c")
    with pytest.raises(ValidationError, match="distribution must be"):
        parse_distribution("gaussian")


def test_empty_budget_and_unknown_ids(store: Store) -> None:
    procedure = make_procedure(store)
    assert list_components(store, procedure.id) == []
    with pytest.raises(NotFoundError, match="component not found"):
        get_component(store, 999)
    with pytest.raises(NotFoundError, match="procedure not found"):
        list_components(store, 999)


def add_repeatability(store: Store, procedure_id: int) -> StoredComponent:
    return add_component(
        store,
        actor=ACTOR,
        procedure_id=procedure_id,
        name="repeatability",
        kind=ComponentKind.TYPE_A,
        distribution=Distribution.NORMAL,
        estimate="0.03",
        degrees_of_freedom=9,
        source="10 repeated readings, 2026-12-01",
    )


def test_add_and_list_components(store: Store) -> None:
    procedure = make_procedure(store)
    stored = add_repeatability(store, procedure.id)
    assert stored.component.estimate == Decimal("0.03")
    assert stored.source.startswith("10 repeated")
    assert [c.component.name for c in list_components(store, procedure.id)] == ["repeatability"]
    audit = store.list_audit(entity_type="procedure", entity_id=procedure.id)
    assert audit[0].action == "procedure.uncertainty_add"


def add_resolution(store: Store, procedure_id: int, **overrides: str) -> StoredComponent:
    values = {"estimate": "0.005", "sensitivity": "1"}
    values.update(overrides)
    return add_component(
        store,
        actor=ACTOR,
        procedure_id=procedure_id,
        name="resolution",
        kind=ComponentKind.TYPE_B,
        distribution=Distribution.RECTANGULAR,
        estimate=values["estimate"],
        sensitivity=values["sensitivity"],
    )


def test_add_component_refusals(store: Store) -> None:
    procedure = make_procedure(store)
    add_repeatability(store, procedure.id)
    with pytest.raises(ConflictError, match="already exists"):
        add_repeatability(store, procedure.id)
    with pytest.raises(ValidationError, match="sensitivity"):
        add_resolution(store, procedure.id, sensitivity="0")
    with pytest.raises(ValidationError, match="estimate"):
        add_resolution(store, procedure.id, estimate="-0.005")
    set_procedure_active(store, actor=ACTOR, procedure_id=procedure.id, active=False)
    with pytest.raises(BlockedError, match="inactive"):
        add_resolution(store, procedure.id)


def test_procedure_budget_combines_stored_components(store: Store) -> None:
    procedure = make_procedure(store)
    with pytest.raises(BlockedError, match="no uncertainty components"):
        procedure_budget(store, procedure.id)
    add_repeatability(store, procedure.id)
    add_resolution(store, procedure.id, estimate="0.04")
    budget = procedure_budget(store, procedure.id)
    assert budget.procedure_code == "PROC-CAL"
    assert budget.unit == ""
    # repeatability 0.03 normal; resolution 0.04 rectangular -> 0.04/sqrt(3)
    expected = (Decimal("0.0009") + Decimal("0.0016") / 3).sqrt()
    assert abs(budget.result.combined - expected) < Decimal("1e-20")
    assert budget.result.coverage_factor == 2


def test_remove_component(store: Store) -> None:
    procedure = make_procedure(store)
    stored = add_repeatability(store, procedure.id)
    removed = remove_component(store, actor=ACTOR, component_id=stored.id)
    assert removed.component.name == "repeatability"
    assert list_components(store, procedure.id) == []
    with pytest.raises(BlockedError, match="no uncertainty"):
        procedure_budget(store, procedure.id)
    with pytest.raises(NotFoundError, match="component not found"):
        remove_component(store, actor=ACTOR, component_id=stored.id)
