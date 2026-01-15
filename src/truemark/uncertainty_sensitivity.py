"""Sensitivity ranking for uncertainty budgets.

A budget's combined variance is the sum of squared contributions,
so each component owns a share of that variance. Ranking by share
answers the practical question a budget review asks: where would
effort actually move the expanded uncertainty? Halving a component
that owns 2% of the variance barely changes ``U``; halving the one
that owns 70% changes it materially. The ranking therefore reports
shares, the cumulative share in rank order, the smallest set of
components covering a target share (the dominant set), and two
what-if figures per component: the expanded uncertainty if that
component alone were halved, and the factor it alone would have to
shrink by for the budget to meet a stated target ``U``.

All arithmetic stays in Decimal, matching uncertainty.compute_budget.
A component can never, on its own, pull ``U`` below the root-sum-
square of the others; targets under that floor are reported as
unreachable by that component rather than as a negative factor.
"""

from decimal import Decimal, localcontext
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.uncertainty import BudgetComponent, BudgetResult, compute_budget


class SensitivityRow(NamedTuple):
    rank: int
    name: str
    kind: str
    contribution: Decimal
    variance_share_pct: Decimal
    cumulative_share_pct: Decimal
    expanded_if_halved: Decimal


class SensitivityReport(NamedTuple):
    rows: tuple[SensitivityRow, ...]
    combined: Decimal
    expanded: Decimal
    dominant_names: tuple[str, ...]
    dominant_share_pct: Decimal


def _ranked(result: BudgetResult) -> list[BudgetComponent]:
    return sorted(
        result.components,
        key=lambda component: (-(component.contribution**2), component.name),
    )


def _expanded_with(components: tuple[BudgetComponent, ...], coverage_factor: Decimal) -> Decimal:
    return compute_budget(list(components), coverage_factor=coverage_factor).expanded


def sensitivity_report(
    result: BudgetResult, *, dominant_target_pct: Decimal = Decimal(80)
) -> SensitivityReport:
    """Rank components by variance share, largest first.

    ``dominant_target_pct`` is the cumulative share the dominant set
    must cover (default 80%); it must lie in (0, 100]. Ties break by
    name so the ranking is stable across runs and reviews.
    """
    if not dominant_target_pct.is_finite() or not 0 < dominant_target_pct <= 100:
        raise ValidationError(
            f"dominant target must be in (0, 100] percent, got {dominant_target_pct}"
        )
    if result.combined == 0:
        raise ValidationError("a zero combined uncertainty has no sensitivity ranking")
    rows: list[SensitivityRow] = []
    cumulative = Decimal(0)
    dominant: list[str] = []
    with localcontext() as context:
        context.prec = 40
        for rank, component in enumerate(_ranked(result), start=1):
            share_pct = result.variance_share(component) * 100
            cumulative += share_pct
            halved = tuple(
                item._replace(estimate=item.estimate / 2) if item is component else item
                for item in result.components
            )
            rows.append(
                SensitivityRow(
                    rank=rank,
                    name=component.name,
                    kind=component.kind.value,
                    contribution=component.contribution,
                    variance_share_pct=share_pct,
                    cumulative_share_pct=cumulative,
                    expanded_if_halved=_expanded_with(halved, result.coverage_factor),
                )
            )
            if not dominant or rows[-2].cumulative_share_pct < dominant_target_pct:
                dominant.append(component.name)
    return SensitivityReport(
        rows=tuple(rows),
        combined=result.combined,
        expanded=result.expanded,
        dominant_names=tuple(dominant),
        dominant_share_pct=rows[len(dominant) - 1].cumulative_share_pct,
    )


def required_shrink_factor(result: BudgetResult, *, name: str, target_expanded: Decimal) -> Decimal:
    """Factor one component must shrink by for ``U`` to meet a target.

    Returns 1 when the budget already meets the target, and refuses
    when the remaining components alone exceed it: no improvement to
    this component, even eliminating it, could reach the target, and
    reporting a factor would pretend otherwise.
    """
    if not target_expanded.is_finite() or target_expanded <= 0:
        raise ValidationError(
            f"target expanded uncertainty must be positive, got {target_expanded}"
        )
    matches = [component for component in result.components if component.name == name]
    if not matches:
        raise ValidationError(f"budget has no component named {name!r}")
    if result.expanded <= target_expanded:
        return Decimal(1)
    component = matches[0]
    with localcontext() as context:
        context.prec = 40
        target_combined = target_expanded / result.coverage_factor
        others_variance = result.combined**2 - component.contribution**2
        headroom = target_combined**2 - others_variance
        if headroom < 0:
            raise ValidationError(
                f"target {target_expanded} is unreachable by shrinking {name!r} alone; "
                "the other components already exceed it"
            )
        allowed = headroom.sqrt()
        if component.contribution == 0:
            raise ValidationError(f"component {name!r} contributes nothing to shrink")
        return allowed / abs(component.contribution)


def improvement_leverage(result: BudgetResult, *, name: str) -> Decimal:
    """Percent ``U`` falls if the named component is halved.

    The single number a review needs to decide whether chasing this
    component is worth the effort at all.
    """
    report = sensitivity_report(result)
    for row in report.rows:
        if row.name == name:
            return (result.expanded - row.expanded_if_halved) / result.expanded * 100
    raise ValidationError(f"budget has no component named {name!r}")
