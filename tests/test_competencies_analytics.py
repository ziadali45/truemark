"""Competency analytics: levels, assessors, waves, progression."""

import pytest

from helpers import ACTOR, make_technician
from truemark.competencies import record_competency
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
    instrument_type: str = "caliper",
    assessor: str = "lead",
) -> None:
    record_competency(
        store,
        actor=ACTOR,
        technician_id=technician_id,
        instrument_type=instrument_type,
        level=level,
        assessed_on=assessed_on,
        expires_on=expires_on,
        assessor=assessor,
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
    assert load[0].assessor == "lead"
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
