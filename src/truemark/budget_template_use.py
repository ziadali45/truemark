"""Applying an approved template to a procedure budget."""

from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.budget_template_apply import APPLICATION_COLUMNS, TemplateApplication
from truemark.budget_template_components import template_components
from truemark.budget_templates import COLUMNS, BudgetTemplate, get_template, list_templates
from truemark.budgets import list_components
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError
from truemark.procedures import get_procedure
from truemark.store import Store
from truemark.validation import decimal_text, parse_decimal


def apply_template(
    store: Store,
    *,
    actor: str,
    template_id: int,
    procedure_id: int,
    on: str,
    replace: bool = False,
) -> TemplateApplication:
    day = parse_date("on", on)
    with store.mutation(actor) as actor:
        template = get_template(store, template_id)
        if template.status != "approved":
            raise BlockedError(
                f"budget template {template.code} is {template.status}; "
                "only approved templates apply"
            )
        procedure = get_procedure(store, procedure_id)
        if not procedure.active:
            raise BlockedError(f"procedure {procedure.code} is inactive")
        existing = list_components(store, procedure_id)
        if existing and not replace:
            raise ConflictError(
                f"procedure {procedure.code} already has {len(existing)} budget "
                "components; pass replace to overwrite them"
            )
        if existing:
            store.execute(
                "DELETE FROM uncertainty_components WHERE procedure_id = ?", (procedure_id,)
            )
        copied = 0
        for item in template_components(store, template_id):
            records.insert_fields(
                store,
                "uncertainty_components",
                {
                    "procedure_id": procedure_id,
                    "name": item.name,
                    "kind": item.kind.value,
                    "distribution": item.distribution.value,
                    "estimate": decimal_text(item.estimate),
                    "sensitivity": decimal_text(item.sensitivity),
                    "degrees_of_freedom": item.degrees_of_freedom,
                    "source": item.source or f"template {template.code}",
                },
            )
            copied += 1
        application_id = records.insert_fields(
            store,
            "budget_template_applications",
            {
                "template_id": template_id,
                "procedure_id": procedure_id,
                "applied_on": day.isoformat(),
                "applied_by": actor,
                "components_copied": copied,
                "replaced_existing": 1 if existing else 0,
            },
        )
        records.audit_change(
            store,
            actor,
            "budget_template.apply",
            "procedure",
            procedure_id,
            f"{template.code}->{procedure.code}:{copied}",
        )
    return records.get_record(
        store,
        TemplateApplication,
        "budget_template_applications",
        APPLICATION_COLUMNS,
        application_id,
        "template application",
    )


def template_applications(
    store: Store, *, procedure_id: int | None = None
) -> list[TemplateApplication]:
    return records.list_filtered(
        store,
        TemplateApplication,
        "budget_template_applications",
        APPLICATION_COLUMNS,
        [("procedure_id", procedure_id)],
        "applied_on DESC, id DESC",
    )


def find_template_for(
    store: Store, *, parameter: str, unit: str, value: str
) -> list[BudgetTemplate]:
    """Approved templates whose range covers one measured value.

    Narrowest range first, so the most specific approved budget
    for a reading is the first answer; an empty list means the
    laboratory has no approved budget covering that value and
    must not borrow one from a neighbouring range.
    """
    point = parse_decimal("value", value)
    rows = store.query_all(
        f"SELECT {COLUMNS} FROM budget_templates "
        "WHERE status = 'approved' AND parameter = ? AND unit = ? "
        "AND CAST(range_low AS REAL) <= CAST(? AS REAL) "
        "AND CAST(range_high AS REAL) >= CAST(? AS REAL) "
        "ORDER BY CAST(range_high AS REAL) - CAST(range_low AS REAL), code",
        (parameter, unit, str(point), str(point)),
    )
    return [records.from_row(BudgetTemplate, row) for row in rows]


class TemplateCoverage(NamedTuple):
    parameter: str
    unit: str
    approved_templates: int
    lowest_range_low: Decimal | None
    highest_range_high: Decimal | None


def template_coverage(store: Store) -> list[TemplateCoverage]:
    """Approved range coverage per parameter, gaps visible as ranges."""
    groups: dict[tuple[str, str], list[Decimal]] = {}
    counts: dict[tuple[str, str], int] = {}
    for template in list_templates(store, status="approved"):
        key = (template.parameter, template.unit)
        counts[key] = counts.get(key, 0) + 1
        groups.setdefault(key, []).extend([template.range_low, template.range_high])
    return [
        TemplateCoverage(
            parameter=parameter,
            unit=unit,
            approved_templates=counts[(parameter, unit)],
            lowest_range_low=min(values),
            highest_range_high=max(values),
        )
        for (parameter, unit), values in sorted(groups.items())
    ]
