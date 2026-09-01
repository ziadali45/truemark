"""Competency analytics: levels, assessors and expiry waves.

The matrix says who may take work today; analytics asks
whether the bench is deepening or hollowing. Level
distribution shows whether senior cover is broad or one
person deep, assessor load names whose judgement the whole
matrix rests on, and expiry waves turn scattered dates
into the quarters where reassessment capacity must exist.

Assessor load is read alongside mean level: an assessor
who grades everybody generously and one who grades
everybody harshly both make the matrix incomparable, even
when their throughput looks healthy. Progression counts
level gains per instrument type, so reassessment at the
same level is visible as motion without growth.
"""

from itertools import pairwise
from typing import NamedTuple

from truemark.competencies import Competency, list_competencies
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


def _current(store: Store, as_of: str) -> list[Competency]:
    day = parse_date("as_of", as_of)
    latest: dict[tuple[int, str], Competency] = {}
    for record in list_competencies(store):
        if record.assessed_on <= day <= record.expires_on:
            key = (record.technician_id, record.instrument_type)
            if key not in latest or record.assessed_on > latest[key].assessed_on:
                latest[key] = record
    return list(latest.values())


class LevelRow(NamedTuple):
    level: int
    current_records: int
    technicians: int
    instrument_types: int
    share_pct: float | None
    verdict: str


def level_distribution(store: Store, *, as_of: str) -> list[LevelRow]:
    """Current competency records grouped by level, 1 to 5.

    A pyramid with one lead and no level fours is a
    succession problem; a bench stuck at level two cannot
    take the work the scope claims. Share is over current
    records only, so expired history cannot flatter depth.
    """
    current = _current(store, as_of)
    rows: list[LevelRow] = []
    for level in range(1, 6):
        mine = [record for record in current if record.level == level]
        share = round(100.0 * len(mine) / len(current), 1) if current else None
        if level >= 4 and len({r.technician_id for r in mine}) == 1:
            verdict = "senior cover is one person"
        elif level >= 4 and not mine:
            verdict = "no senior cover at this level"
        elif level <= 2 and share is not None and share > 60:
            verdict = "bench stuck junior"
        elif mine:
            verdict = "ordinary depth"
        else:
            verdict = "empty level"
        rows.append(
            LevelRow(
                level=level,
                current_records=len(mine),
                technicians=len({record.technician_id for record in mine}),
                instrument_types=len({record.instrument_type for record in mine}),
                share_pct=share,
                verdict=verdict,
            )
        )
    return rows


class AssessorLoad(NamedTuple):
    assessor: str
    assessments: int
    technicians_assessed: int
    mean_level: float | None
    latest_on: str | None
    verdict: str


def assessor_load(store: Store) -> list[AssessorLoad]:
    """Who assessed the bench, and how generously.

    Competency is only as consistent as its assessors. One
    assessor awarding every level five, or one person
    assessing everybody, are both findings an accreditation
    assessor will reach independently.
    """
    grouped: dict[str, list[Competency]] = {}
    for record in list_competencies(store):
        grouped.setdefault(record.assessor or "(unrecorded)", []).append(record)
    rows: list[AssessorLoad] = []
    total = sum(len(records) for records in grouped.values())
    for assessor, records in grouped.items():
        mean = round(sum(r.level for r in records) / len(records), 2) if records else None
        if assessor == "(unrecorded)":
            verdict = "assessor not recorded"
        elif total and len(records) * 2 > total:
            verdict = "one judgement carries the matrix"
        elif mean is not None and mean >= 4.5:
            verdict = "generous grading"
        elif mean is not None and mean <= 1.5:
            verdict = "harsh grading"
        else:
            verdict = "ordinary load"
        rows.append(
            AssessorLoad(
                assessor=assessor,
                assessments=len(records),
                technicians_assessed=len({r.technician_id for r in records}),
                mean_level=mean,
                latest_on=max(r.assessed_on for r in records).isoformat() if records else None,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.assessments, row.assessor))


class ExpiryWave(NamedTuple):
    quarter: str
    expiring: int
    technicians: int
    sole_holder_types: int
    cumulative_pct: float | None
    verdict: str


def expiry_wave(store: Store, *, as_of: str, quarters: int = 8) -> list[ExpiryWave]:
    """Current competencies expiring quarter by quarter.

    Renewals due lists people; the wave sizes the
    reassessment programme before the matrix turns red.
    """
    if quarters < 1 or quarters > 20:
        raise ValidationError("quarters must be between 1 and 20")
    day = parse_date("as_of", as_of)
    current = _current(store, as_of)
    holders: dict[str, set[int]] = {}
    for record in current:
        holders.setdefault(record.instrument_type, set()).add(record.technician_id)
    buckets: dict[tuple[int, int], list[Competency]] = {}
    for record in current:
        key = (record.expires_on.year, (record.expires_on.month - 1) // 3 + 1)
        buckets.setdefault(key, []).append(record)
    rows: list[ExpiryWave] = []
    cumulative = 0
    first = day.year * 4 + (day.month - 1) // 3
    for offset in range(quarters):
        year, quarter = divmod(first + offset, 4)
        quarter += 1
        expiring = buckets.get((year, quarter), [])
        cumulative += len(expiring)
        sole = len(
            {
                record.instrument_type
                for record in expiring
                if len(holders.get(record.instrument_type, set())) == 1
            }
        )
        if sole and expiring:
            verdict = "sole holders expire here"
        elif current and len(expiring) * 3 >= len(current):
            verdict = "a third of the bench"
        elif expiring:
            verdict = "routine reassessment"
        else:
            verdict = "quiet quarter"
        rows.append(
            ExpiryWave(
                quarter=f"{year}-Q{quarter}",
                expiring=len(expiring),
                technicians=len({r.technician_id for r in expiring}),
                sole_holder_types=sole,
                cumulative_pct=round(100.0 * cumulative / len(current), 1) if current else None,
                verdict=verdict,
            )
        )
    return rows


class TechnicianProgression(NamedTuple):
    technician_id: int
    instrument_types: int
    assessments: int
    current_types: int
    best_level: int | None
    level_gains: int
    verdict: str


def technician_progression(store: Store, *, as_of: str) -> list[TechnicianProgression]:
    """Assessment history per technician, gains counted.

    A bench that never gains levels is training in name
    only. Gains count reassessments above the previous
    level for the same type, so breadth and depth both
    show; expired-only technicians are named, not hidden.
    """
    current = _current(store, as_of)
    current_types: dict[int, set[str]] = {}
    for record in current:
        current_types.setdefault(record.technician_id, set()).add(record.instrument_type)
    grouped: dict[int, list[Competency]] = {}
    for record in list_competencies(store):
        grouped.setdefault(record.technician_id, []).append(record)
    rows: list[TechnicianProgression] = []
    for technician_id, records in grouped.items():
        by_type: dict[str, list[Competency]] = {}
        for record in records:
            by_type.setdefault(record.instrument_type, []).append(record)
        gains = 0
        for series in by_type.values():
            ordered = sorted(series, key=lambda r: (r.assessed_on, r.id))
            gains += sum(1 for earlier, later in pairwise(ordered) if later.level > earlier.level)
        live = len(current_types.get(technician_id, set()))
        if live == 0:
            verdict = "nothing current"
        elif gains >= 2:
            verdict = "clearly progressing"
        elif len(records) >= 3 and gains == 0:
            verdict = "reassessed, never rising"
        else:
            verdict = "ordinary progression"
        rows.append(
            TechnicianProgression(
                technician_id=technician_id,
                instrument_types=len(by_type),
                assessments=len(records),
                current_types=live,
                best_level=max((r.level for r in records), default=None),
                level_gains=gains,
                verdict=verdict,
            )
        )
    rank = {"nothing current": 0, "reassessed, never rising": 1}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 2), row.technician_id))
