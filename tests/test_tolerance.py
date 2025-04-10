"""Tolerance stack-up arithmetic."""

from decimal import Decimal

import pytest

from truemark.errors import ValidationError
from truemark.tolerance import fits_within, stack_up


def test_worst_case_and_statistical_stack_up() -> None:
    stack = stack_up(
        [
            (Decimal("10"), Decimal("0.03")),
            (Decimal("20"), Decimal("0.04")),
        ]
    )
    assert stack.nominal_total == Decimal("30")
    assert stack.worst_case_tolerance == Decimal("0.07")
    assert stack.statistical_tolerance == Decimal("0.05")
    assert stack.contributors == 2
    assert stack.dominant_share_percent == Decimal("64")
    assert fits_within(stack, limit=Decimal("0.07"))
    assert not fits_within(stack, limit=Decimal("0.06"))
    assert fits_within(stack, limit=Decimal("0.06"), statistical=True)
    with pytest.raises(ValidationError, match="at least one part"):
        stack_up([])
    with pytest.raises(ValidationError, match="must not be negative"):
        stack_up([(Decimal(1), Decimal("-0.1"))])
