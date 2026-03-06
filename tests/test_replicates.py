"""Replicate readings: entry rules, freezing and summary statistics."""

from decimal import Decimal

import pytest

from helpers import ACTOR, complete_job, make_job, make_point
from truemark.errors import InvalidTransitionError, NotFoundError, ValidationError
from truemark.measurements import record_reading
from truemark.replicates import (
    add_replicate,
    get_replicate,
    list_replicates,
    replicate_summary,
    replicate_values,
)
from truemark.specs import CalibrationJob
from truemark.store import Store

D = Decimal


def _seeded_point(store: Store) -> int:
    job = make_job(store)
    return make_point(store, job.id).id


def _add(store: Store, point_id: int, value: str, phase: str = "as_found") -> None:
    add_replicate(
        store,
        actor=ACTOR,
        point_id=point_id,
        phase=phase,
        value=value,
        recorded_on="2026-12-05",
    )


def test_add_list_and_values_in_entry_order(store: Store) -> None:
    point_id = _seeded_point(store)
    for value in ("10.02", "9.98", "10.01"):
        _add(store, point_id, value)
    rows = list_replicates(store, point_id)
    assert [row.value for row in rows] == [D("10.02"), D("9.98"), D("10.01")]
    assert rows[0].recorded_by == ACTOR
    assert rows[0].phase == "as_found"
    assert replicate_values(store, point_id, phase="as_found") == [
        D("10.02"),
        D("9.98"),
        D("10.01"),
    ]
    assert replicate_values(store, point_id, phase="as_left") == []
    assert get_replicate(store, rows[1].id).value == D("9.98")
    with pytest.raises(NotFoundError, match="replicate not found"):
        get_replicate(store, 999)


def test_summary_exact_statistics(store: Store) -> None:
    point_id = _seeded_point(store)
    for value in ("10", "11", "12"):
        _add(store, point_id, value)
    summary = replicate_summary(store, point_id, phase="as_found")
    assert summary.sample_size == 3
    assert summary.mean == D("11")
    assert summary.sample_sd == D("1")
    assert summary.minimum == D("10")
    assert summary.maximum == D("12")
    assert summary.value_range == D("2")
    assert summary.rsd_pct == D("100") / D("11")


def test_summary_empty_and_singleton(store: Store) -> None:
    point_id = _seeded_point(store)
    empty = replicate_summary(store, point_id, phase="as_found")
    assert empty.sample_size == 0
    assert empty.mean is None and empty.sample_sd is None and empty.rsd_pct is None
    _add(store, point_id, "10.5")
    single = replicate_summary(store, point_id, phase="as_found")
    assert single.sample_size == 1
    assert single.mean == D("10.5")
    assert single.sample_sd is None and single.rsd_pct is None
    assert single.value_range == D("0")


def test_as_left_replicates_need_as_found_reading(store: Store) -> None:
    point_id = _seeded_point(store)
    with pytest.raises(ValidationError, match="as_found reading first"):
        _add(store, point_id, "10.1", phase="as_left")
    record_reading(store, actor=ACTOR, point_id=point_id, phase="as_found", value="10.9")
    _add(store, point_id, "10.1", phase="as_left")
    assert replicate_values(store, point_id, phase="as_left") == [D("10.1")]


def test_invalid_phase_and_value_refused(store: Store) -> None:
    point_id = _seeded_point(store)
    with pytest.raises(ValidationError, match="phase"):
        _add(store, point_id, "10.1", phase="during")
    with pytest.raises(ValidationError):
        _add(store, point_id, "not-a-number")
    with pytest.raises(NotFoundError, match="measurement point not found"):
        _add(store, 999, "10.1")


def test_replicates_freeze_with_completed_job(store: Store, job: CalibrationJob) -> None:
    point = make_point(store, job.id)
    _add(store, point.id, "10.0")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.0")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.1")
    complete_job(store, job.id)
    with pytest.raises(InvalidTransitionError, match="replicates are frozen"):
        _add(store, point.id, "10.2")
