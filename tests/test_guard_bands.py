"""Guard-band alpha variants: widths, limits, decisions, refusals."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.guard_bands import ALPHA_LEVELS, alpha_level, guard_width, parse_alpha


def test_alpha_catalogue_is_ordered_strictest_last() -> None:
    alphas = [level.alpha for level in ALPHA_LEVELS]
    assert alphas == sorted(alphas, reverse=True)
    widths = [guard_width(Decimal("0.1"), level) for level in ALPHA_LEVELS]
    assert widths == sorted(widths)
    # 2.5% nearly reproduces the stored whole-U guard band.
    assert guard_width(Decimal("0.1"), alpha_level(Decimal("0.025"))) == Decimal("0.098")


def test_parse_alpha_accepts_fraction_and_percent() -> None:
    assert parse_alpha("0.05").z_value == Decimal("1.6449")
    assert parse_alpha(" 5% ").alpha == Decimal("0.05")
    assert parse_alpha("0.1%").alpha == Decimal("0.001")
    for bad in ("0.03", "3%", "0", "-0.05", "soon", "NaN", "%"):
        with pytest.raises(ValidationError):
            parse_alpha(bad)


def test_guard_width_refusals_and_coverage_factor() -> None:
    level = alpha_level(Decimal("0.05"))
    with pytest.raises(ValidationError):
        guard_width(Decimal("-0.1"), level)
    with pytest.raises(ValidationError):
        guard_width(Decimal("0.1"), level, coverage_factor=Decimal("0"))
    wider_k = guard_width(Decimal("0.1"), level, coverage_factor=Decimal("1"))
    assert wider_k == 2 * guard_width(Decimal("0.1"), level)
