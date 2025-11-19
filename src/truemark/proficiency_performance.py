"""Provider and parameter performance summaries over PT history.

Both summaries aggregate the laboratory's own scored results; the
provider view separates schemes so a provider whose assigned values
run consistently high (or low) against the lab is visible, and the
parameter view ranks measurands by how the lab actually performs.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.proficiency_analytics import OwnEntry, _mean, own_entries
from truemark.store import Store


class PerformanceSummary(NamedTuple):
    group: str
    measurand: str
    unit: str
    rounds: int
    satisfactory: int
    questionable: int
    unsatisfactory: int
    satisfactory_pct: Decimal
    mean_z: Decimal
    mean_abs_en: Decimal
    worst_abs_z: Decimal


def _summarise(group: str, entries: list[OwnEntry]) -> PerformanceSummary:
    satisfactory = sum(1 for e in entries if e.verdict == "satisfactory")
    return PerformanceSummary(
        group=group,
        measurand=entries[0].measurand,
        unit=entries[0].unit,
        rounds=len(entries),
        satisfactory=satisfactory,
        questionable=sum(1 for e in entries if e.verdict == "questionable"),
        unsatisfactory=sum(1 for e in entries if e.verdict == "unsatisfactory"),
        satisfactory_pct=Decimal(100 * satisfactory) / len(entries),
        mean_z=_mean([e.z_score for e in entries]),
        mean_abs_en=_mean([abs(e.en_number) for e in entries]),
        worst_abs_z=max(abs(e.z_score) for e in entries),
    )


def _grouped(store: Store, key: str) -> list[PerformanceSummary]:
    groups: dict[tuple[str, str, str], list[OwnEntry]] = {}
    for entry in own_entries(store):
        label = entry.provider or "(no provider)" if key == "provider" else entry.measurand
        groups.setdefault((label, entry.measurand, entry.unit), []).append(entry)
    return [
        _summarise(label, entries) for (label, _measurand, _unit), entries in sorted(groups.items())
    ]


def provider_performance(store: Store) -> list[PerformanceSummary]:
    """Own-lab performance per provider and parameter."""
    return _grouped(store, "provider")


def parameter_performance(store: Store) -> list[PerformanceSummary]:
    """Own-lab performance per parameter, worst satisfactory rate first."""
    return sorted(
        _grouped(store, "parameter"),
        key=lambda s: (s.satisfactory_pct, -s.worst_abs_z, s.measurand),
    )
