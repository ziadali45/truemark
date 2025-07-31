"""Components of an uncertainty budget template.

Components may only change while the template is a draft;
approval freezes the set that procedures will copy.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.budget_templates import get_template
from truemark.budgets import parse_distribution, parse_kind
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.uncertainty import ComponentKind, Distribution


class TemplateComponent(NamedTuple):
    id: int
    template_id: int
    name: str
    source: str
    kind: ComponentKind
    distribution: Distribution
    estimate: Decimal
    sensitivity: Decimal
    degrees_of_freedom: int | None


COMPONENT_COLUMNS = (
    "id, template_id, name, kind, distribution, estimate, sensitivity, degrees_of_freedom, source"
)


def add_template_component(
    store: Store,
    *,
    actor: str,
    template_id: int,
    name: str,
    kind: str,
    distribution: str,
    estimate: str,
    sensitivity: str = "1",
    degrees_of_freedom: int | None = None,
    source: str | None = None,
) -> TemplateComponent:
    component_name = validation.require_text("name", name, max_length=100)
    estimate_value = validation.parse_non_negative_decimal("estimate", estimate)
    sensitivity_value = validation.parse_positive_decimal("sensitivity", sensitivity)
    if degrees_of_freedom is not None and (
        isinstance(degrees_of_freedom, bool) or degrees_of_freedom < 1
    ):
        raise ValidationError(f"degrees_of_freedom must be >= 1, got {degrees_of_freedom}")
    with store.mutation(actor) as actor:
        template = get_template(store, template_id)
        if template.status != "draft":
            raise BlockedError(
                f"budget template {template.code} is {template.status}; "
                "only drafts accept components"
            )
        clash = store.query_one(
            "SELECT id FROM budget_template_components WHERE template_id = ? AND name = ?",
            (template_id, component_name),
        )
        if clash is not None:
            raise ConflictError(f"component already exists on {template.code}: {component_name}")
        component_id = records.insert_fields(
            store,
            "budget_template_components",
            {
                "template_id": template_id,
                "name": component_name,
                "kind": parse_kind(kind).value,
                "distribution": parse_distribution(distribution).value,
                "estimate": validation.decimal_text(estimate_value),
                "sensitivity": validation.decimal_text(sensitivity_value),
                "degrees_of_freedom": degrees_of_freedom,
                "source": validation.optional_text("source", source, max_length=500),
            },
        )
        records.audit_change(
            store,
            actor,
            "budget_template.component_add",
            "budget_template",
            template_id,
            f"{template.code}:{component_name}",
        )
    return get_template_component(store, component_id)


def get_template_component(store: Store, component_id: int) -> TemplateComponent:
    return records.get_record(
        store,
        TemplateComponent,
        "budget_template_components",
        COMPONENT_COLUMNS,
        component_id,
        "template component",
    )


def template_components(store: Store, template_id: int) -> list[TemplateComponent]:
    get_template(store, template_id)
    return records.list_records(
        store,
        TemplateComponent,
        f"SELECT {COMPONENT_COLUMNS} FROM budget_template_components "
        "WHERE template_id = ? ORDER BY name",
        (template_id,),
    )
