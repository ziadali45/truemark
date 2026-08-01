"""Competency analytics: levels, assessors and expiry waves.

The matrix says who may take work today; analytics asks
whether the bench is deepening or hollowing. Level
distribution shows whether senior cover is broad or one
person deep, assessor load names whose judgement the whole
matrix rests on, and expiry waves turn scattered dates
into the quarters where reassessment capacity must exist.
"""

from typing import NamedTuple

from truemark.competencies import Competency, list_competencies
from truemark.dates import parse_date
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
