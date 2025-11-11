"""Round-over-round PT analytics for the laboratory's own results.

Per-round scoring answers "did we pass this round"; trending answers
"are we drifting". Entries are grouped by parameter (measurand +
unit) in round order, z/En are carried exactly as scored, and bias
is only claimed with at least three rounds all on the same side of
the assigned value and a mean |z| of at least one.
"""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.proficiency import PtRound, list_rounds
from truemark.proficiency_results import ScoredResult, scored_results
from truemark.store import Store


def iter_scored(store: Store) -> Iterator[tuple[PtRound, ScoredResult]]:
    """Every scored result with its round, in round-code order."""
    for pt_round in list_rounds(store):
        for scored in scored_results(store, pt_round.id):
            yield pt_round, scored


class OwnEntry(NamedTuple):
    round_code: str
    measurand: str
    unit: str
    provider: str
    opened_on: date | None
    value: Decimal
    z_score: Decimal
    en_number: Decimal
    verdict: str


def own_entries(store: Store) -> list[OwnEntry]:
    """The lab's own results across rounds, oldest round first."""
    entries = [
        OwnEntry(
            pt_round.code,
            pt_round.measurand,
            pt_round.unit,
            pt_round.provider,
            pt_round.opened_on,
            scored.value,
            scored.z_score,
            scored.en_number,
            scored.verdict,
        )
        for pt_round, scored in iter_scored(store)
        if scored.is_own_lab
    ]
    return sorted(entries, key=lambda e: (e.opened_on or date.min, e.round_code))


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values)


def _by_parameter(entries: list[OwnEntry]) -> dict[tuple[str, str], list[OwnEntry]]:
    grouped: dict[tuple[str, str], list[OwnEntry]] = {}
    for entry in entries:
        grouped.setdefault((entry.measurand, entry.unit), []).append(entry)
    return grouped


class TrendEntry(NamedTuple):
    measurand: str
    unit: str
    round_code: str
    provider: str
    z_score: Decimal
    en_number: Decimal
    verdict: str
    delta_z: Decimal | None
    rolling_mean_z: Decimal


def parameter_trend(store: Store, *, measurand: str | None = None) -> list[TrendEntry]:
    """z/En per parameter round over round, with change and 3-round mean."""
    trend: list[TrendEntry] = []
    for (parameter, unit), entries in sorted(_by_parameter(own_entries(store)).items()):
        if measurand is not None and parameter != measurand:
            continue
        for index, entry in enumerate(entries):
            window = entries[max(0, index - 2) : index + 1]
            trend.append(
                TrendEntry(
                    measurand=parameter,
                    unit=unit,
                    round_code=entry.round_code,
                    provider=entry.provider,
                    z_score=entry.z_score,
                    en_number=entry.en_number,
                    verdict=entry.verdict,
                    delta_z=None if index == 0 else entry.z_score - entries[index - 1].z_score,
                    rolling_mean_z=_mean([e.z_score for e in window]),
                )
            )
    return trend


class BiasReport(NamedTuple):
    measurand: str
    unit: str
    rounds: int
    mean_z: Decimal
    mean_abs_z: Decimal
    mean_en: Decimal
    slope_z_per_round: Decimal
    positive: int
    negative: int
    biased: bool
    drifting: bool


def _slope(values: list[Decimal]) -> Decimal:
    """Least-squares slope per round; zero when fewer than two points."""
    count = len(values)
    if count < 2:
        return Decimal(0)
    mean_x = Decimal(count - 1) / 2
    mean_y = _mean(values)
    numerator = sum(
        ((Decimal(i) - mean_x) * (v - mean_y) for i, v in enumerate(values)), Decimal(0)
    )
    denominator = sum(((Decimal(i) - mean_x) ** 2 for i in range(count)), Decimal(0))
    return numerator / denominator


def bias_reports(store: Store) -> list[BiasReport]:
    """Per-parameter bias and drift flags over the own-lab history."""
    reports = []
    for (parameter, unit), entries in sorted(_by_parameter(own_entries(store)).items()):
        zs = [entry.z_score for entry in entries]
        mean_z = _mean(zs)
        positive = sum(1 for z in zs if z > 0)
        negative = sum(1 for z in zs if z < 0)
        slope = _slope(zs)
        same_side = max(positive, negative) == len(zs)
        reports.append(
            BiasReport(
                measurand=parameter,
                unit=unit,
                rounds=len(zs),
                mean_z=mean_z,
                mean_abs_z=_mean([abs(z) for z in zs]),
                mean_en=_mean([e.en_number for e in entries]),
                slope_z_per_round=slope,
                positive=positive,
                negative=negative,
                biased=len(zs) >= 3 and same_side and abs(mean_z) >= 1,
                drifting=len(zs) >= 3 and abs(slope) >= Decimal("0.5"),
            )
        )
    return reports
