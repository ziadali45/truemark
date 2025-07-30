"""Budget template approval, evaluation and application."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from test_budget_templates import add_repeatability, make_template
from test_procedures import make_procedure
from truemark.budget_template_apply import (
    approve_template,
    evaluate_template,
    retire_template,
    template_component_shares,
)
from truemark.budget_template_components import add_template_component
from truemark.budget_template_use import (
    apply_template,
    find_template_for,
    template_applications,
    template_coverage,
)
from truemark.budgets import list_components, procedure_budget
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError
from truemark.store import Store


def approved_template(store: Store) -> int:
    template = make_template(store)
    add_repeatability(store, template.id)
    add_template_component(
        store,
        actor=ACTOR,
        template_id=template.id,
        name="reference",
        kind="type_b",
        distribution="normal",
        estimate="0.04",
    )
    approve_template(store, actor="bob", template_id=template.id, on="2026-12-20")
    return template.id


def test_approval_needs_second_person_and_components(store: Store) -> None:
    template = make_template(store)
    with pytest.raises(BlockedError, match="cannot be approved by its creator"):
        approve_template(store, actor=ACTOR, template_id=template.id, on="2026-12-20")
    with pytest.raises(BlockedError, match="has no components"):
        approve_template(store, actor="bob", template_id=template.id, on="2026-12-20")
    add_repeatability(store, template.id)
    approved = approve_template(store, actor="bob", template_id=template.id, on="2026-12-20")
    assert approved.status == "approved"
    assert approved.approved_by == "bob"
    with pytest.raises(BlockedError, match="only drafts accept components"):
        add_template_component(
            store,
            actor=ACTOR,
            template_id=template.id,
            name="late",
            kind="type_b",
            distribution="normal",
            estimate="0.01",
        )
    retired = retire_template(store, actor=ACTOR, template_id=template.id)
    assert retired.status == "retired"
    with pytest.raises(InvalidTransitionError, match="is retired, not approved"):
        retire_template(store, actor=ACTOR, template_id=template.id)


def test_evaluate_template(store: Store) -> None:
    template_id = approved_template(store)
    evaluation = evaluate_template(store, template_id)
    assert evaluation.components == 2
    assert evaluation.combined_uncertainty == Decimal("0.05")
    assert evaluation.expanded_uncertainty == Decimal("0.1")
    assert evaluation.dominant_component == "reference"
    shares = template_component_shares(store, template_id)
    assert [(s.component_name, s.variance_share_pct) for s in shares] == [
        ("reference", Decimal("64.0")),
        ("repeatability", Decimal("36.0")),
    ]
    empty = make_template(store, code="EMPTY-1")
    with pytest.raises(BlockedError, match="no components to evaluate"):
        evaluate_template(store, empty.id)


def test_apply_template_copies_and_records(store: Store) -> None:
    template_id = approved_template(store)
    procedure = make_procedure(store)
    application = apply_template(
        store, actor=ACTOR, template_id=template_id, procedure_id=procedure.id, on="2026-12-21"
    )
    assert application.components_copied == 2
    assert not application.replaced_existing
    assert [c.name for c in list_components(store, procedure.id)] == [
        "reference",
        "repeatability",
    ]
    assert procedure_budget(store, procedure.id).result.expanded_reported == Decimal("0.1")
    with pytest.raises(ConflictError, match="already has 2 budget components"):
        apply_template(
            store, actor=ACTOR, template_id=template_id, procedure_id=procedure.id, on="2026-12-22"
        )
    replaced = apply_template(
        store,
        actor=ACTOR,
        template_id=template_id,
        procedure_id=procedure.id,
        on="2026-12-22",
        replace=True,
    )
    assert replaced.replaced_existing
    assert len(template_applications(store, procedure_id=procedure.id)) == 2
    coverage = template_coverage(store)
    assert coverage[0].parameter == "length"
    assert coverage[0].highest_range_high == Decimal("300")


def test_find_template_for_value(store: Store) -> None:
    approved_template(store)
    found = find_template_for(store, parameter="length", unit="mm", value="250")
    assert [template.code for template in found] == ["LEN-MM-300"]
    assert find_template_for(store, parameter="length", unit="mm", value="301") == []
    assert find_template_for(store, parameter="mass", unit="g", value="10") == []


def test_apply_refuses_draft_template(store: Store) -> None:
    template = make_template(store)
    procedure = make_procedure(store)
    with pytest.raises(BlockedError, match="only approved templates apply"):
        apply_template(
            store, actor=ACTOR, template_id=template.id, procedure_id=procedure.id, on="2026-12-21"
        )
