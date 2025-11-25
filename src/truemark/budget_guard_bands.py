"""Guard-band widths implied by a procedure's uncertainty budget.

A budget already states the combined standard uncertainty ``u_c``
and the expanded uncertainty ``U = k * u_c``. This module states
the guard width each alpha level would apply to readings taken
under that procedure: ``w = z(1 - alpha) * u_c``, exact Decimal
from the unrounded combined uncertainty (never from the rounded
reported ``U``, which is for quoting). Reviewers use it when
agreeing a decision rule with a customer: the 2.5% width is the
familiar ``0.98 * U`` at ``k = 2``, and the other rows price
stricter or looser false-accept risk in the procedure's own unit.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.budgets import procedure_budget
from truemark.errors import ValidationError
from truemark.guard_bands import ALPHA_LEVELS, AlphaLevel
from truemark.store import Store


class BudgetGuardBand(NamedTuple):
    procedure_code: str
    unit: str
    alpha: Decimal
    label: str
    z_value: Decimal
    combined_uncertainty: Decimal
    expanded_uncertainty: Decimal
    guard_width: Decimal
    width_pct_of_expanded: Decimal


def budget_guard_bands(
    store: Store,
    procedure_id: int,
    *,
    alphas: tuple[AlphaLevel, ...] | None = None,
    coverage_factor: Decimal = Decimal(2),
) -> list[BudgetGuardBand]:
    """Guard width per alpha for one procedure's budget, loosest first.

    Refusals are the budget's own: a missing procedure, no
    components, or mixed template-point units all refuse before any
    width is stated, so a width is never quoted for a budget that
    does not exist.
    """
    levels = alphas if alphas is not None else ALPHA_LEVELS
    if not levels:
        raise ValidationError("at least one alpha level is required")
    budget = procedure_budget(store, procedure_id, coverage_factor=coverage_factor)
    result = budget.result
    rows: list[BudgetGuardBand] = []
    for level in levels:
        width = level.z_value * result.combined
        pct = width / result.expanded * Decimal(100) if result.expanded > 0 else Decimal(0)
        rows.append(
            BudgetGuardBand(
                procedure_code=budget.procedure_code,
                unit=budget.unit,
                alpha=level.alpha,
                label=level.label,
                z_value=level.z_value,
                combined_uncertainty=result.combined,
                expanded_uncertainty=result.expanded,
                guard_width=width,
                width_pct_of_expanded=pct,
            )
        )
    return rows
