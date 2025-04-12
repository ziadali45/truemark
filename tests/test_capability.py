"""Process capability indices."""

from decimal import Decimal

import pytest

from truemark.capability import capability, sigma_from_range
from truemark.errors import ValidationError


def test_capability_indices() -> None:
    centred = capability(
        mean=Decimal(10),
        sigma=Decimal("0.1"),
        lower_limit=Decimal("9.5"),
        upper_limit=Decimal("10.5"),
    )
    assert centred.cp == centred.cpk
    assert centred.verdict == "capable"
    shifted = capability(
        mean=Decimal("10.3"),
        sigma=Decimal("0.1"),
        lower_limit=Decimal("9.5"),
        upper_limit=Decimal("10.5"),
    )
    assert shifted.cpk < shifted.cp
    assert shifted.verdict == "not capable"
    assert sigma_from_range(Decimal("0.2326"), 5) == Decimal("0.1")
    with pytest.raises(ValidationError, match="sigma must be positive"):
        capability(
            mean=Decimal(0), sigma=Decimal(0), lower_limit=Decimal(-1), upper_limit=Decimal(1)
        )
    with pytest.raises(ValidationError, match="subgroup size"):
        sigma_from_range(Decimal(1), 11)
