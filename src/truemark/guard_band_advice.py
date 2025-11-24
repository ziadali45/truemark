"""What would have to change for a job to pass at a given alpha?

The alpha comparison shows where a job flips; this module turns
that into the two questions a reviewer asks next. First, per point:
how small would the expanded uncertainty have to be for this
reading to pass at this risk level (the headroom), or is the
reading itself outside tolerance so no uncertainty reduction can
save it? Second, per job: what is the strictest alpha at which the
whole job still passes, and which point is carrying the risk?
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.errors import ValidationError
from truemark.guard_band_report import job_guard_band_rows, job_guard_band_summary
from truemark.guard_bands import ALPHA_LEVELS, DEFAULT_COVERAGE_FACTOR, AlphaLevel, parse_alpha
from truemark.jobs import get_job
from truemark.measurements import list_points
from truemark.specs import Decision, MeasurementPoint
from truemark.store import Store


def max_uncertainty_for_pass(
    margin: Decimal,
    level: AlphaLevel,
    *,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> Decimal | None:
    """Largest expanded uncertainty that still passes at ``level``.

    ``margin`` is signed distance inside tolerance. Passing needs
    ``z * U / k <= margin``, so ``U <= k * margin / z``. A reading
    outside tolerance (negative margin) cannot be rescued by a
    smaller uncertainty and returns ``None``; a reading exactly on
    a limit passes only at zero uncertainty.
    """
    if coverage_factor <= 0:
        raise ValidationError("coverage_factor must be positive")
    if margin < 0:
        return None
    return coverage_factor * margin / level.z_value


class HeadroomRow(NamedTuple):
    label: str
    phase: str
    alpha: Decimal
    decision: str
    uncertainty: Decimal
    max_uncertainty: Decimal | None
    headroom: Decimal | None
    action: str


def _phase_and_margin(point: MeasurementPoint) -> tuple[str, Decimal | None]:
    measured = point.as_left if point.as_left is not None else point.as_found
    if measured is None:
        return "unmeasured", None
    phase = "as_left" if point.as_left is not None else "as_found"
    margin = min(
        measured - (point.nominal - point.tolerance_minus),
        point.nominal + point.tolerance_plus - measured,
    )
    return phase, margin


def job_guard_band_headroom(
    store: Store,
    job_id: int,
    *,
    alphas: tuple[AlphaLevel, ...] | None = None,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> list[HeadroomRow]:
    """Per point and alpha: uncertainty headroom and the needed action."""
    levels = alphas if alphas is not None else ALPHA_LEVELS
    decisions = {
        (row.label, row.alpha): row.decision
        for row in job_guard_band_rows(
            store, job_id, alphas=levels, coverage_factor=coverage_factor
        )
    }
    rows: list[HeadroomRow] = []
    for point in list_points(store, job_id):
        phase, margin = _phase_and_margin(point)
        for level in levels:
            decision = decisions[(point.label, level.alpha)]
            if margin is None:
                rows.append(
                    HeadroomRow(
                        point.label,
                        phase,
                        level.alpha,
                        decision,
                        point.uncertainty,
                        None,
                        None,
                        "record a reading",
                    )
                )
                continue
            ceiling = max_uncertainty_for_pass(margin, level, coverage_factor=coverage_factor)
            if ceiling is None:
                action, headroom = "adjust the reading; uncertainty cannot rescue it", None
            elif decision == Decision.PASS.value:
                action, headroom = "passes at this alpha", ceiling - point.uncertainty
            else:
                action = "reduce uncertainty or accept a looser alpha"
                headroom = ceiling - point.uncertainty
            rows.append(
                HeadroomRow(
                    point.label,
                    phase,
                    level.alpha,
                    decision,
                    point.uncertainty,
                    ceiling,
                    headroom,
                    action,
                )
            )
    return rows


class GuardBandAdvice(NamedTuple):
    job_code: str
    recorded_rule: str
    strictest_passing_alpha: Decimal | None
    first_nonpassing_alpha: Decimal | None
    flipping_points: int
    riskiest_point: str | None
    riskiest_risk_pct: float | None
    recommendation: str


def job_guard_band_advice(
    store: Store,
    job_id: int,
    *,
    coverage_factor: Decimal = DEFAULT_COVERAGE_FACTOR,
) -> GuardBandAdvice:
    """Strictest alpha the whole job passes, and what to do about it."""
    job = get_job(store, job_id)
    summary = job_guard_band_summary(store, job_id, coverage_factor=coverage_factor)
    passing = [row.alpha for row in summary if row.overall == Decision.PASS.value]
    nonpassing = [row.alpha for row in summary if row.overall != Decision.PASS.value]
    strictest = min(passing) if passing else None
    first_nonpassing = max(nonpassing) if nonpassing else None
    rows = job_guard_band_rows(store, job_id, coverage_factor=coverage_factor)
    by_label: dict[str, dict[Decimal, str]] = {}
    for row in rows:
        by_label.setdefault(row.label, {})[row.alpha] = row.decision
    loosest, tightest = ALPHA_LEVELS[0].alpha, ALPHA_LEVELS[-1].alpha
    flipping = sum(
        1
        for outcomes in by_label.values()
        if outcomes.get(loosest) == Decision.PASS.value
        and outcomes.get(tightest) != Decision.PASS.value
    )
    measured_rows = [row for row in rows if row.specific_risk_pct is not None]
    riskiest = max(measured_rows, key=lambda row: row.specific_risk_pct or 0.0, default=None)
    if strictest is not None and first_nonpassing is None:
        recommendation = "passes at every supported alpha; certify under the recorded rule"
    elif strictest is not None:
        recommendation = (
            f"passes down to alpha {strictest}; tighter than that needs "
            "smaller uncertainty or an adjusted reading"
        )
    elif any(row.overall == Decision.FAIL.value for row in summary):
        recommendation = "fails at some alpha; adjust the reading before certifying"
    else:
        recommendation = "indeterminate at every alpha; reduce uncertainty or record readings"
    return GuardBandAdvice(
        job_code=job.code,
        recorded_rule=job.decision_rule,
        strictest_passing_alpha=strictest,
        first_nonpassing_alpha=first_nonpassing,
        flipping_points=flipping,
        riskiest_point=riskiest.label if riskiest else None,
        riskiest_risk_pct=riskiest.specific_risk_pct if riskiest else None,
        recommendation=recommendation,
    )


def parse_alpha_choice(value: str | None) -> tuple[AlphaLevel, ...] | None:
    """CLI helper: one named alpha, or ``None`` for every level."""
    return (parse_alpha(value),) if value else None
