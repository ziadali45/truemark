"""Monte Carlo cross-check of analytic uncertainty budgets.

Monte Carlo propagation (GUM Supplement 1) compared against the
analytic combined uncertainty catches components that do not
combine as claimed. Runs are stored with seed and trial count,
flagged divergent past the stated tolerance; components are drawn
normal at their weighted standard uncertainty.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.budget_template_components import template_components
from truemark.budget_templates import get_template
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.monte_carlo import propagate_normal
from truemark.store import Store
from truemark.uncertainty import BudgetComponent, compute_budget

MAX_TRIALS = 200_000


class CrossCheck(NamedTuple):
    id: int
    template_id: int
    run_on: date
    run_by: str
    trials: int
    seed: int
    component_count: int
    tolerance_pct: Decimal
    analytic_combined: Decimal
    monte_carlo_sd: Decimal
    monte_carlo_mean: Decimal
    coverage_low: Decimal
    coverage_high: Decimal
    divergence_pct: Decimal
    divergent: bool


_COLUMNS = (
    "id, template_id, run_on, run_by, trials, seed, component_count, tolerance_pct,"
    " analytic_combined, monte_carlo_sd, monte_carlo_mean, coverage_low, coverage_high,"
    " divergence_pct, divergent"
)


def get_cross_check(store: Store, check_id: int) -> CrossCheck:
    table = "uncertainty_cross_checks"
    return records.get_record(store, CrossCheck, table, _COLUMNS, check_id, "cross-check")


def list_cross_checks(
    store: Store,
    *,
    template_id: int | None = None,
    divergent_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[CrossCheck]:
    if template_id is not None:
        get_template(store, template_id)
    filters: list[tuple[str, object]] = [("template_id", template_id)]
    if divergent_only:
        filters.append(("divergent", 1))
    return records.list_filtered(
        store,
        CrossCheck,
        "uncertainty_cross_checks",
        _COLUMNS,
        filters,
        "run_on DESC, id DESC",
        page=(limit, offset),
    )


def run_cross_check(
    store: Store,
    *,
    actor: str,
    template_id: int,
    run_on: str,
    trials: int = 20_000,
    seed: int = 20261225,
    tolerance_pct: str = "2",
) -> CrossCheck:
    """Propagate one template budget both ways and store the verdict."""
    day = parse_date("run_on", run_on)
    tolerance = validation.parse_positive_decimal("tolerance_pct", tolerance_pct)
    if tolerance > 100:
        raise ValidationError(f"tolerance_pct must be at most 100, got {tolerance}")
    if isinstance(trials, bool) or not 1000 <= trials <= MAX_TRIALS:
        raise ValidationError(f"trials must be between 1000 and {MAX_TRIALS}, got {trials}")
    template = get_template(store, template_id)
    if template.status == "retired":
        raise BlockedError(f"budget template {template.code} is retired")
    components = [
        BudgetComponent(
            name=row.name,
            kind=row.kind,
            distribution=row.distribution,
            estimate=row.estimate,
            sensitivity=row.sensitivity,
            degrees_of_freedom=row.degrees_of_freedom,
        )
        for row in template_components(store, template_id)
    ]
    analytic = compute_budget(components, coverage_factor=template.coverage_factor)
    if analytic.combined == 0:
        raise ValidationError(f"budget template {template.code} has zero combined uncertainty")
    sampled = propagate_normal(
        estimate=Decimal(0),
        components=[abs(component.contribution) for component in components],
        trials=trials,
        seed=seed,
    )
    divergence = abs(sampled.standard_deviation - analytic.combined)
    divergence_pct = divergence / analytic.combined * 100
    text = validation.decimal_text
    with store.mutation(actor) as actor:
        check_id = records.insert_fields(
            store,
            "uncertainty_cross_checks",
            {
                "template_id": template_id,
                "run_on": day.isoformat(),
                "run_by": actor,
                "trials": trials,
                "seed": seed,
                "component_count": len(components),
                "tolerance_pct": text(tolerance),
                "analytic_combined": text(analytic.combined),
                "monte_carlo_sd": text(sampled.standard_deviation),
                "monte_carlo_mean": text(sampled.mean),
                "coverage_low": text(sampled.coverage_low),
                "coverage_high": text(sampled.coverage_high),
                "divergence_pct": text(divergence_pct),
                "divergent": 1 if divergence_pct > tolerance else 0,
            },
        )
        verdict = "divergent" if divergence_pct > tolerance else "agree"
        detail = f"{template.code}: {verdict} at {divergence_pct:.3f}% (tolerance {tolerance}%)"
        records.audit_change(
            store, actor, "budget_template.cross_check", "budget_template", template_id, detail
        )
    return get_cross_check(store, check_id)


class LatestCrossCheck(NamedTuple):
    template_code: str
    template_status: str
    run_on: date
    trials: int
    analytic_combined: Decimal
    monte_carlo_sd: Decimal
    divergence_pct: Decimal
    tolerance_pct: Decimal
    divergent: bool


def latest_cross_checks(store: Store, *, divergent_only: bool = False) -> list[LatestCrossCheck]:
    """The most recent cross-check per template, worst divergence first."""
    rows = store.query_all(
        "SELECT t.code, t.status, c.run_on, c.trials, c.analytic_combined,"
        " c.monte_carlo_sd, c.divergence_pct, c.tolerance_pct, c.divergent"
        " FROM uncertainty_cross_checks c JOIN budget_templates t ON t.id = c.template_id"
        " WHERE c.id = (SELECT MAX(id) FROM uncertainty_cross_checks"
        " WHERE template_id = c.template_id)"
        " ORDER BY CAST(c.divergence_pct AS REAL) DESC, t.code"
    )
    result: list[LatestCrossCheck] = []
    for row in rows:
        divergent = bool(row["divergent"])
        if divergent_only and not divergent:
            continue
        result.append(
            LatestCrossCheck(
                template_code=str(row["code"]),
                template_status=str(row["status"]),
                run_on=date.fromisoformat(str(row["run_on"])),
                trials=int(row["trials"]),
                analytic_combined=Decimal(str(row["analytic_combined"])),
                monte_carlo_sd=Decimal(str(row["monte_carlo_sd"])),
                divergence_pct=Decimal(str(row["divergence_pct"])),
                tolerance_pct=Decimal(str(row["tolerance_pct"])),
                divergent=divergent,
            )
        )
    return result


def cross_check_summary(store: Store) -> dict[str, object]:
    """Run totals and how many templates currently diverge."""
    row = records.require_row(
        store,
        "SELECT COUNT(*) AS runs, COALESCE(SUM(divergent), 0) AS divergent_runs,"
        " COUNT(DISTINCT template_id) AS templates_checked FROM uncertainty_cross_checks",
        (),
        "cross-check summary query returned no row",
    )
    latest = latest_cross_checks(store)
    return {
        "total_runs": int(row["runs"]),
        "divergent_runs": int(row["divergent_runs"]),
        "templates_checked": int(row["templates_checked"]),
        "templates_currently_divergent": sum(1 for check in latest if check.divergent),
    }
