"""Exact PT statistics: z, En, verdict bands, robust outliers."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.proficiency_stats import (
    Verdict,
    en_number,
    mad,
    median,
    outlier_flags,
    robust_scores,
    score_result,
    verdict_for,
    z_score,
)

D = Decimal


def test_z_score_exact() -> None:
    assert z_score(D("10.30"), D("10.00"), D("0.15")) == D("2")
    assert z_score(D("9.55"), D("10.00"), D("0.15")) == D("-3")
    with pytest.raises(ValidationError):
        z_score(D("1"), D("1"), D("0"))


def test_en_number_exact_pythagorean() -> None:
    # sqrt(0.3^2 + 0.4^2) = 0.5 exactly, so En = 0.25 / 0.5 = 0.5.
    assert en_number(D("10.25"), D("10.00"), D("0.3"), D("0.4")) == D("0.5")
    assert en_number(D("9.50"), D("10.00"), D("0.3"), D("0.4")) == D("-1")
    with pytest.raises(ValidationError):
        en_number(D("1"), D("1"), D("0"), D("0"))
    with pytest.raises(ValidationError):
        en_number(D("1"), D("1"), D("-0.1"), D("0.2"))


def test_verdict_bands_at_boundaries() -> None:
    assert verdict_for(D("2")) is Verdict.SATISFACTORY
    assert verdict_for(D("-2")) is Verdict.SATISFACTORY
    assert verdict_for(D("2.0001")) is Verdict.QUESTIONABLE
    assert verdict_for(D("-2.9999")) is Verdict.QUESTIONABLE
    assert verdict_for(D("3")) is Verdict.UNSATISFACTORY
    assert verdict_for(D("-4.5")) is Verdict.UNSATISFACTORY


def test_score_result_combines_z_and_en() -> None:
    score = score_result(
        value=D("10.45"),
        assigned=D("10.00"),
        sigma_pt=D("0.15"),
        lab_uncertainty=D("0.3"),
        assigned_uncertainty=D("0.4"),
    )
    assert score.z_score == D("3")
    assert score.en_number == D("0.9")
    assert score.verdict is Verdict.UNSATISFACTORY
    assert score.en_satisfactory is True


def test_median_and_mad() -> None:
    assert median([D("3"), D("1"), D("2")]) == D("2")
    assert median([D("1"), D("2"), D("3"), D("4")]) == D("2.5")
    assert mad([D("1"), D("2"), D("3"), D("4"), D("100")]) == D("1")
    with pytest.raises(ValidationError):
        median([])


def test_outlier_flags_robust() -> None:
    values = [D("10.0"), D("10.1"), D("9.9"), D("10.05"), D("9.95"), D("14.0")]
    flags = outlier_flags(values)
    assert flags == [False, False, False, False, False, True]
    scores = robust_scores(values)
    assert scores[5] > D("3.5")
    assert robust_scores([]) == []
    assert outlier_flags([D("5"), D("5"), D("5")]) == [False, False, False]
