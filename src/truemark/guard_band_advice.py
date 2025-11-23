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
from truemark.guard_band_report import job_guard_band_rows
from truemark.guard_bands import ALPHA_LEVELS, DEFAULT_COVERAGE_FACTOR, AlphaLevel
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
