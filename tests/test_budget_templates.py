"""Uncertainty budget templates: drafting and components."""

from decimal import Decimal
from typing import Any

import pytest

from helpers import ACTOR
from truemark.budget_template_components import (
    TemplateComponent,
    add_template_component,
    template_components,
)
from truemark.budget_templates import (
    BudgetTemplate,
    create_template,
    get_template,
    list_templates,
)
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.store import Store
from truemark.uncertainty import ComponentKind, Distribution


def make_template(store: Store, code: str = "LEN-MM-300", **overrides: Any) -> BudgetTemplate:
    fields: dict[str, Any] = {
        "parameter": "length",
        "unit": "mm",
        "range_low": "0",
        "range_high": "300",
    }
    fields.update(overrides)
    return create_template(store, actor=ACTOR, code=code, **fields)


def _component(
    store: Store,
    template_id: int,
    name: str,
    kind: str,
    distribution: str,
    estimate: str,
    **kwargs: Any,
) -> TemplateComponent:
    return add_template_component(
        store,
        actor=ACTOR,
        template_id=template_id,
        name=name,
        kind=kind,
        distribution=distribution,
        estimate=estimate,
        **kwargs,
    )


def add_repeatability(store: Store, template_id: int) -> None:
    _component(
        store,
        template_id,
        "repeatability",
        "type_a",
        "normal",
        "0.03",
        degrees_of_freedom=9,
        source="ten repeated readings",
    )


def test_template_draft_lifecycle(store: Store) -> None:
    template = make_template(store)
    assert template.status == "draft"
    assert template.coverage_factor == Decimal("2")
    assert template.covers(Decimal("300"))
    assert not template.covers(Decimal("300.01"))
    assert get_template(store, template.id).code == "LEN-MM-300"
    assert [t.code for t in list_templates(store, parameter="length")] == ["LEN-MM-300"]
    assert list_templates(store, parameter="mass") == []
    assert list_templates(store, status="approved") == []


def test_template_validation(store: Store) -> None:
    make_template(store)
    with pytest.raises(ConflictError, match="already exists"):
        make_template(store)
    with pytest.raises(ValidationError, match="must exceed range_low"):
        make_template(store, code="BAD-RANGE", range_low="10", range_high="10")
    with pytest.raises(ValidationError, match="at most 10"):
        make_template(store, code="BAD-K", range_high="1", coverage_factor="11")
    with pytest.raises(NotFoundError, match="budget template not found"):
        get_template(store, 999)
    with pytest.raises(ValidationError, match="unknown budget template status"):
        list_templates(store, status="pending")


def test_template_components(store: Store) -> None:
    template = make_template(store)
    add_repeatability(store, template.id)
    component = _component(store, template.id, "resolution", "type_b", "rectangular", "0.005")
    assert component.kind is ComponentKind.TYPE_B
    assert component.distribution is Distribution.RECTANGULAR
    names = [item.name for item in template_components(store, template.id)]
    assert names == ["repeatability", "resolution"]
    with pytest.raises(ConflictError, match="already exists"):
        add_repeatability(store, template.id)
    with pytest.raises(ValidationError, match="degrees_of_freedom"):
        _component(store, template.id, "bad-dof", "type_a", "normal", "0.01", degrees_of_freedom=0)
    with pytest.raises(ValidationError, match="kind must be one of"):
        _component(store, template.id, "bad-kind", "type_c", "normal", "0.01")
