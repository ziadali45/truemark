"""Proficiency-testing statistics with exact decimal arithmetic.

z-score:  z = (x - X) / sigma_pt, where X is the assigned value
and sigma_pt the standard deviation for proficiency assessment.
Verdicts follow the usual ISO 13528 bands: |z| <= 2 satisfactory,
2 < |z| < 3 questionable, |z| >= 3 unsatisfactory.

En number: En = (x - X) / sqrt(U_lab^2 + U_ref^2) using expanded
uncertainties; |En| <= 1 is satisfactory. The square root is taken
in a 40-digit decimal context so results are reproducible and do
not depend on binary floating point.

Outlier flagging uses the median and MAD (median absolute
deviation) with the 0.6745 consistency constant; a robust score
above 3.5 flags a result for review. It never deletes data.
"""

from decimal import Decimal, localcontext
from enum import StrEnum
from typing import NamedTuple

from truemark.errors import ValidationError


class Verdict(StrEnum):
    SATISFACTORY = "satisfactory"
    QUESTIONABLE = "questionable"
    UNSATISFACTORY = "unsatisfactory"


class Score(NamedTuple):
    z_score: Decimal
    en_number: Decimal
    verdict: Verdict
    en_satisfactory: bool


def _require_positive(field: str, value: Decimal) -> Decimal:
    if value <= 0:
        raise ValidationError(f"{field} must be positive, got {value}")
    return value


def z_score(value: Decimal, assigned: Decimal, sigma_pt: Decimal) -> Decimal:
    _require_positive("sigma_pt", sigma_pt)
    return (value - assigned) / sigma_pt


def en_number(
    value: Decimal, assigned: Decimal, lab_uncertainty: Decimal, ref_uncertainty: Decimal
) -> Decimal:
    if lab_uncertainty < 0 or ref_uncertainty < 0:
        raise ValidationError("uncertainties must not be negative")
    with localcontext() as context:
        context.prec = 40
        denominator = (lab_uncertainty**2 + ref_uncertainty**2).sqrt()
        if denominator == 0:
            raise ValidationError("combined uncertainty is zero; En is undefined")
        return (value - assigned) / denominator


def verdict_for(z: Decimal) -> Verdict:
    magnitude = abs(z)
    if magnitude <= 2:
        return Verdict.SATISFACTORY
    if magnitude < 3:
        return Verdict.QUESTIONABLE
    return Verdict.UNSATISFACTORY


def score_result(
    *,
    value: Decimal,
    assigned: Decimal,
    sigma_pt: Decimal,
    lab_uncertainty: Decimal,
    assigned_uncertainty: Decimal,
) -> Score:
    z = z_score(value, assigned, sigma_pt)
    en = en_number(value, assigned, lab_uncertainty, assigned_uncertainty)
    return Score(
        z_score=z,
        en_number=en,
        verdict=verdict_for(z),
        en_satisfactory=abs(en) <= 1,
    )


def median(values: list[Decimal]) -> Decimal:
    if not values:
        raise ValidationError("median of no values is undefined")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def mad(values: list[Decimal]) -> Decimal:
    centre = median(values)
    return median([abs(v - centre) for v in values])


def robust_scores(values: list[Decimal]) -> list[Decimal]:
    """Modified z-scores (Iglewicz-Hoaglin); zero MAD gives zeroes.

    When every value but the outliers sits exactly on the median,
    MAD is zero and the statistic is undefined; returning zeroes
    keeps the flag conservative instead of inventing a scale.
    """
    if not values:
        return []
    centre = median(values)
    spread = mad(values)
    if spread == 0:
        return [Decimal(0)] * len(values)
    factor = Decimal("0.6745")
    return [factor * (value - centre) / spread for value in values]


def outlier_flags(values: list[Decimal], *, threshold: Decimal = Decimal("3.5")) -> list[bool]:
    return [abs(score) > threshold for score in robust_scores(values)]
