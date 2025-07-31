"""Uncertainty budget templates per measurement parameter.

A template is the laboratory's approved starting budget for one
parameter over a stated range (length in millimetres from 0 to
300, say). Drafts are edited freely; approval freezes the
component set, and only an approved template may be applied to a
procedure, copying its components into that procedure's own
budget. The procedure budget then lives independently — later
template revisions never rewrite procedures or certificates.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.errors import ValidationError
from truemark.store import Store

STATUSES = ("draft", "approved", "retired")


class BudgetTemplate(NamedTuple):
    id: int
    code: str
    parameter: str
    unit: str
    range_low: Decimal
    range_high: Decimal
    coverage_factor: Decimal
    status: str
    created_by: str
    approved_by: str
    approved_on: date | None
    note: str

    def covers(self, value: Decimal) -> bool:
        return self.range_low <= value <= self.range_high


COLUMNS = (
    "id, code, parameter, unit, range_low, range_high, coverage_factor, "
    "status, created_by, approved_by, approved_on, note"
)


def create_template(
    store: Store,
    *,
    actor: str,
    code: str,
    parameter: str,
    unit: str,
    range_low: str,
    range_high: str,
    coverage_factor: str = "2",
    note: str | None = None,
) -> BudgetTemplate:
    cleaned = validation.require_code("code", code)
    low = validation.parse_decimal("range_low", range_low)
    high = validation.parse_decimal("range_high", range_high)
    if high <= low:
        raise ValidationError(f"range_high {high} must exceed range_low {low}")
    factor = validation.parse_positive_decimal("coverage_factor", coverage_factor)
    if factor > 10:
        raise ValidationError(f"coverage_factor must be at most 10, got {factor}")
    with store.mutation(actor) as actor:
        template_id = records.create_coded(
            store,
            actor,
            "budget_templates",
            "budget template",
            "budget_template",
            cleaned,
            {
                "parameter": validation.require_text("parameter", parameter, max_length=64),
                "unit": validation.require_text("unit", unit, max_length=32),
                "range_low": validation.decimal_text(low),
                "range_high": validation.decimal_text(high),
                "coverage_factor": validation.decimal_text(factor),
                "created_by": actor,
                "note": validation.optional_text("note", note),
            },
        )
    return get_template(store, template_id)


def get_template(store: Store, template_id: int) -> BudgetTemplate:
    return records.get_record(
        store, BudgetTemplate, "budget_templates", COLUMNS, template_id, "budget template"
    )


def list_templates(
    store: Store,
    *,
    status: str | None = None,
    parameter: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[BudgetTemplate]:
    records.validate_status("budget template", status, STATUSES)
    return records.list_filtered(
        store,
        BudgetTemplate,
        "budget_templates",
        COLUMNS,
        [("parameter", parameter), ("status", status)],
        "parameter, range_low, code",
        page=(limit, offset),
    )
