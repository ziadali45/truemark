"""Approving, evaluating and applying budget templates.

Approval is a second-person act: the creator cannot approve
their own template. Applying copies components into a procedure
budget in one transaction, optionally replacing what is there;
the application itself is recorded so a procedure budget can be
traced back to the template revision that seeded it.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.budget_template_components import template_components
from truemark.budget_templates import BudgetTemplate, get_template
from truemark.dates import parse_date
from truemark.errors import BlockedError
from truemark.store import Store
from truemark.uncertainty import BudgetComponent, compute_budget


class TemplateEvaluation(NamedTuple):
    template_code: str
    parameter: str
    unit: str
    components: int
    combined_uncertainty: Decimal
    expanded_uncertainty: Decimal
    coverage_factor: Decimal
    dominant_component: str


class TemplateApplication(NamedTuple):
    id: int
    template_id: int
    procedure_id: int
    applied_on: date
    applied_by: str
    components_copied: int
    replaced_existing: bool


APPLICATION_COLUMNS = (
    "id, template_id, procedure_id, applied_on, applied_by, components_copied, replaced_existing"
)


def _transition(
    store: Store, *, actor: str, template_id: int, target: str, on: str | None
) -> BudgetTemplate:
    with store.mutation(actor) as actor:
        template = get_template(store, template_id)
        expected = "draft" if target == "approved" else "approved"
        records.require_status("budget template", template.code, template.status, expected)
        assignments: dict[str, object] = {"status": target}
        if target == "approved":
            if actor == template.created_by:
                raise BlockedError(
                    f"budget template {template.code} cannot be approved by its creator"
                )
            if not template_components(store, template_id):
                raise BlockedError(f"budget template {template.code} has no components")
            assignments["approved_by"] = actor
            assignments["approved_on"] = parse_date("on", on).isoformat() if on else None
        records.update_fields(store, "budget_templates", template_id, assignments)
        records.audit_change(
            store, actor, f"budget_template.{target}", "budget_template", template_id, template.code
        )
    return get_template(store, template_id)


def approve_template(store: Store, *, actor: str, template_id: int, on: str) -> BudgetTemplate:
    return _transition(store, actor=actor, template_id=template_id, target="approved", on=on)


def retire_template(store: Store, *, actor: str, template_id: int) -> BudgetTemplate:
    return _transition(store, actor=actor, template_id=template_id, target="retired", on=None)


def evaluate_template(store: Store, template_id: int) -> TemplateEvaluation:
    template = get_template(store, template_id)
    stored = template_components(store, template_id)
    if not stored:
        raise BlockedError(f"budget template {template.code} has no components to evaluate")
    result = compute_budget(
        [
            BudgetComponent(
                name=item.name,
                kind=item.kind,
                distribution=item.distribution,
                estimate=item.estimate,
                sensitivity=item.sensitivity,
                degrees_of_freedom=item.degrees_of_freedom,
            )
            for item in stored
        ],
        coverage_factor=template.coverage_factor,
    )
    dominant = max(result.components, key=lambda c: result.variance_share(c))
    return TemplateEvaluation(
        template_code=template.code,
        parameter=template.parameter,
        unit=template.unit,
        components=len(stored),
        combined_uncertainty=result.combined,
        expanded_uncertainty=result.expanded_reported,
        coverage_factor=template.coverage_factor,
        dominant_component=dominant.name,
    )
