"""Gauge repeatability and reproducibility (average-and-range method).

A measurement system study: several operators measure several
parts repeatedly. Equipment variation (repeatability) comes
from the average range within operator-part cells; appraiser
variation (reproducibility) from the spread of operator means,
corrected for equipment variation. The combined gauge R&R is
judged against total variation or against tolerance.
"""

from decimal import Decimal, localcontext
from typing import NamedTuple

from truemark.errors import ValidationError

# d2* constants for subgroup sizes 2..5 (AIAG MSA manual).
_D2 = {2: Decimal("1.128"), 3: Decimal("1.693"), 4: Decimal("2.059"), 5: Decimal("2.326")}


class GaugeStudy(NamedTuple):
    equipment_variation: Decimal
    appraiser_variation: Decimal
    gauge_rr: Decimal
    percent_of_tolerance: Decimal
    verdict: str


def gauge_rr(
    measurements: dict[str, dict[str, list[Decimal]]],
    *,
    tolerance: Decimal,
) -> GaugeStudy:
    """Average-and-range gauge R&R from operator -> part -> trials."""
    if tolerance <= 0:
        raise ValidationError("tolerance must be positive")
    if len(measurements) < 2:
        raise ValidationError("gauge study needs at least two operators")
    ranges: list[Decimal] = []
    operator_means: list[Decimal] = []
    trials = 0
    for operator, parts in measurements.items():
        if not parts:
            raise ValidationError(f"operator {operator} measured no parts")
        values: list[Decimal] = []
        for part, readings in parts.items():
            if not 2 <= len(readings) <= 5:
                raise ValidationError(f"operator {operator} part {part} needs 2-5 trials")
            trials = len(readings)
            ranges.append(max(readings) - min(readings))
            values.extend(readings)
        operator_means.append(sum(values, Decimal(0)) / Decimal(len(values)))
    average_range = sum(ranges, Decimal(0)) / Decimal(len(ranges))
    with localcontext() as context:
        context.prec = 40
        equipment = average_range / _D2[trials]
        mean_spread = max(operator_means) - min(operator_means)
        appraiser_raw = mean_spread / _D2[len(operator_means)]
        part_count = Decimal(len(next(iter(measurements.values()))))
        corrected = appraiser_raw**2 - equipment**2 / (part_count * Decimal(trials))
        appraiser = corrected.sqrt() if corrected > 0 else Decimal(0)
        combined = (equipment**2 + appraiser**2).sqrt()
    percent = combined * Decimal(6) / tolerance * Decimal(100)
    verdict = "acceptable" if percent < 10 else ("conditional" if percent <= 30 else "unacceptable")
    return GaugeStudy(
        equipment_variation=equipment,
        appraiser_variation=appraiser,
        gauge_rr=combined,
        percent_of_tolerance=percent,
        verdict=verdict,
    )
