"""Per-job guard-band alpha comparison, for review before issuing.

Decides each recorded reading at every supported alpha level (or a
chosen subset), so a reviewer can see which points flip between
pass and indeterminate as tolerated false-accept risk tightens.
The job's recorded decision rule is untouched.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.guard_bands import (
    ALPHA_LEVELS,
    DEFAULT_COVERAGE_FACTOR,
    AlphaLevel,
    decide_at_alpha,
    guard_width,
)
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.specs import Decision, MeasurementPoint
from truemark.store import Store


class GuardBandRow(NamedTuple):
    label: str
    phase: str
    alpha: Decimal
    decision: str
    measured: Decimal | None
    guard_width: Decimal
    acceptance_low: Decimal
    acceptance_high: Decimal
    acceptance_empty: bool
    specific_risk_pct: float | None


class GuardBandSummary(NamedTuple):
    alpha: Decimal
    z_value: Decimal
    label: str
    points: int
    passed: int
    indeterminate: int
    failed: int
    overall: str


def _chosen_levels(alphas: tuple[AlphaLevel, ...] | None) -> tuple[AlphaLevel, ...]:
    if alphas is None:
        return ALPHA_LEVELS
    if not alphas:
        raise ValidationError("at least one alpha level is required")
    seen: set[Decimal] = set()
    for level in alphas:
        if level.alpha in seen:
            raise ValidationError(f"alpha {level.alpha} given more than once")
        seen.add(level.alpha)
    return alphas


def _reading(point: MeasurementPoint) -> tuple[str, Decimal | None]:
    """As-left when recorded, else as-found, mirroring overall_decision."""
    if point.as_left is not None:
        return "as_left", point.as_left
    if point.as_found is not None:
        return "as_found", point.as_found
    return "unmeasured", None


def job_guard_band_rows(
    store: Store,
    job_id: int,
    *,
    alphas: tuple[AlphaLevel, ...] | None = None,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> list[GuardBandRow]:
    """Every point of a job decided at each chosen alpha, point-major."""
    levels = _chosen_levels(alphas)
    get_job(store, job_id)  # refuse a missing job before listing points
    rows: list[GuardBandRow] = []
    for point in list_points(store, job_id):
        phase, measured = _reading(point)
        for level in levels:
            rows.append(_row(point, phase, measured, level, coverage_factor))
    return rows


def _row(
    point: MeasurementPoint,
    phase: str,
    measured: Decimal | None,
    level: AlphaLevel,
    coverage_factor: Decimal,
) -> GuardBandRow:
    if measured is None:
        width = guard_width(point.uncertainty, level, coverage_factor=coverage_factor)
        low = point.nominal - point.tolerance_minus + width
        high = point.nominal + point.tolerance_plus - width
        decision, risk = Decision.INDETERMINATE, None
    else:
        outcome = decide_at_alpha(
            nominal=point.nominal,
            tolerance_plus=point.tolerance_plus,
            tolerance_minus=point.tolerance_minus,
            uncertainty=point.uncertainty,
            measured=measured,
            level=level,
            coverage_factor=coverage_factor,
        )
        width, low, high = outcome.guard_width, outcome.acceptance_low, outcome.acceptance_high
        decision, risk = outcome.decision, outcome.specific_risk_pct
    return GuardBandRow(
        point.label,
        phase,
        level.alpha,
        decision.value,
        measured,
        width,
        low,
        high,
        low > high,
        risk,
    )


def job_guard_band_summary(
    store: Store,
    job_id: int,
    *,
    alphas: tuple[AlphaLevel, ...] | None = None,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> list[GuardBandSummary]:
    """Pass/indeterminate/fail counts and overall outcome per alpha."""
    levels = _chosen_levels(alphas)
    rows = job_guard_band_rows(store, job_id, alphas=levels, coverage_factor=coverage_factor)
    summaries: list[GuardBandSummary] = []
    for level in levels:
        mine = [row for row in rows if row.alpha == level.alpha]
        failed = sum(1 for row in mine if row.decision == Decision.FAIL.value)
        passed = sum(1 for row in mine if row.decision == Decision.PASS.value)
        indeterminate = len(mine) - failed - passed
        if failed:
            overall = Decision.FAIL
        elif indeterminate or not mine:
            overall = Decision.INDETERMINATE
        else:
            overall = Decision.PASS
        counts = (len(mine), passed, indeterminate, failed, overall.value)
        summaries.append(GuardBandSummary(level.alpha, level.z_value, level.label, *counts))
    return summaries
