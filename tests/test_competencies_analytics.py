"""Competency analytics: levels, assessors, waves, progression."""

import pytest

from helpers import make_competency, make_technician
from truemark.competencies_analytics import (
    assessor_load,
    expiry_wave,
    level_distribution,
    technician_progression,
)
from truemark.errors import ValidationError
from truemark.store import Store


def assess(
    store: Store,
    technician_id: int,
    *,
    level: int,
    assessed_on: str = "2026-01-01",
    expires_on: str = "2027-01-01",
) -> None:
    make_competency(
        store, technician_id, level=level, assessed_on=assessed_on, expires_on=expires_on
    )


def test_levels_assessors_and_wave(store: Store) -> None:
    senior = make_technician(store, code="T01", level=5)
    junior = make_technician(store, code="T02", level=2)
    assess(store, senior.id, level=5, expires_on="2026-09-30")
    assess(store, junior.id, level=2, expires_on="2027-06-30")
    levels = {row.level: row for row in level_distribution(store, as_of="2026-06-01")}
    assert levels[5].verdict == "senior cover is one person"
    assert levels[2].share_pct == 50.0
    assert levels[4].verdict == "no senior cover at this level"
    load = assessor_load(store)
    assert load[0].assessor == "qa-lead"
    assert load[0].verdict == "one judgement carries the matrix"
    wave = expiry_wave(store, as_of="2026-06-01", quarters=4)
    assert wave[1].quarter == "2026-Q3"
    assert wave[1].expiring == 1
    assert wave[1].sole_holder_types == 0
    assert wave[1].verdict == "a third of the bench"
    with pytest.raises(ValidationError):
        expiry_wave(store, as_of="2026-06-01", quarters=0)


def test_technician_progression_counts_gains(store: Store) -> None:
    tech = make_technician(store, code="T01", level=3)
    assess(store, tech.id, level=2, assessed_on="2025-01-01", expires_on="2026-01-01")
    assess(store, tech.id, level=3, assessed_on="2026-01-01", expires_on="2027-01-01")
    assess(store, tech.id, level=4, assessed_on="2026-06-01", expires_on="2027-06-01")
    rows = technician_progression(store, as_of="2026-07-01")
    assert rows[0].assessments == 3
    assert rows[0].level_gains == 2
    assert rows[0].best_level == 4
    assert rows[0].verdict == "clearly progressing"


def test_junior_bench_and_stalled_progression(store: Store) -> None:
    first = make_technician(store, code="T01", level=2)
    second = make_technician(store, code="T02", level=1)
    assess(store, first.id, level=2, expires_on="2026-09-30")
    assess(
        store,
        first.id,
        level=2,
        assessed_on="2025-01-01",
        expires_on="2026-01-01",
    )
    assess(
        store,
        first.id,
        level=2,
        assessed_on="2024-01-01",
        expires_on="2025-01-01",
    )
    assess(store, second.id, level=2, expires_on="2026-09-30")
    levels = {row.level: row for row in level_distribution(store, as_of="2026-06-01")}
    assert levels[2].verdict == "bench stuck junior"
    assert levels[3].verdict == "empty level"
    rows = {row.technician_id: row for row in technician_progression(store, as_of="2026-06-01")}
    assert rows[first.id].verdict == "reassessed, never rising"
    assert rows[second.id].verdict == "ordinary progression"


def test_nothing_current_and_routine_wave(store: Store) -> None:
    tech = make_technician(store, code="T01", level=3)
    assess(
        store,
        tech.id,
        level=3,
        assessed_on="2024-01-01",
        expires_on="2025-01-01",
    )
    rows = technician_progression(store, as_of="2026-06-01")
    assert rows[0].verdict == "nothing current"
    other = make_technician(store, code="T02", level=3)
    assess(store, other.id, level=3, expires_on="2026-09-30")
    third = make_technician(store, code="T03", level=3)
    assess(store, third.id, level=3, expires_on="2028-01-01")
    fourth = make_technician(store, code="T04", level=3)
    assess(store, fourth.id, level=3, expires_on="2028-06-01")
    fifth = make_technician(store, code="T05", level=3)
    assess(store, fifth.id, level=3, expires_on="2028-09-01")
    wave = expiry_wave(store, as_of="2026-06-01", quarters=4)
    assert wave[1].verdict == "routine reassessment"


def test_generous_and_harsh_assessors(store: Store) -> None:
    from helpers import make_competency

    first = make_technician(store, code="T01", level=5)
    second = make_technician(store, code="T02", level=1)
    make_competency(store, first.id, level=5, assessor="generous")
    make_competency(store, first.id, instrument_type="micrometer", level=5, assessor="generous")
    make_competency(store, second.id, level=1, assessor="harsh")
    make_competency(store, second.id, instrument_type="micrometer", level=1, assessor="harsh")
    load = {row.assessor: row for row in assessor_load(store)}
    assert load["generous"].verdict == "generous grading"
    assert load["harsh"].verdict == "harsh grading"


def test_sole_holder_expiry_wave(store: Store) -> None:
    tech = make_technician(store, code="T01", level=4)
    assess(store, tech.id, level=4, expires_on="2026-09-30")
    wave = expiry_wave(store, as_of="2026-06-01", quarters=4)
    assert wave[1].verdict == "sole holders expire here"
    assert wave[0].verdict == "quiet quarter"
    load = assessor_load(store)
    assert load[0].verdict == "one judgement carries the matrix"
