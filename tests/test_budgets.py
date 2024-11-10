"""Stored uncertainty budget components per procedure."""

import pytest

from helpers import ACTOR
from truemark.budgets import get_component, list_components, parse_distribution, parse_kind
from truemark.errors import NotFoundError, ValidationError
from truemark.procedures import create_procedure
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
