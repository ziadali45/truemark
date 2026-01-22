"""Outlier review over replicates: flagging, job sweep and the gate."""

from decimal import Decimal

import pytest

from helpers import ACTOR, complete_job, make_job, make_point
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.jobs import get_job
from truemark.measurements import record_reading
from truemark.outlier_review import (
    get_review,
    list_reviews,
    open_reviews,
    require_no_open_reviews,
    review_job,
    review_point,
)
from truemark.replicates import add_replicate
from truemark.store import Store

D = Decimal
WILD = ("10.0", "10.1", "9.9", "10.2", "9.8", "14.5")
CALM = ("10.0", "10.1", "9.9", "10.2", "9.8", "10.05")


def _add_values(store: Store, point_id: int, values: tuple[str, ...]) -> None:
    for value in values:
        add_replicate(
            store,
            actor=ACTOR,
            point_id=point_id,
            phase="as_found",
            value=value,
            recorded_on="2026-12-05",
        )


def _point_with(store: Store, values: tuple[str, ...], label: str = "P1") -> tuple[int, int]:
    job = make_job(store, code=f"JOB-{label}")
    point = make_point(store, job.id, label=label)
    _add_values(store, point.id, values)
    return job.id, point.id


def test_wild_replicate_flagged_by_both_methods(store: Store) -> None:
    job_id, point_id = _point_with(store, WILD)
    rows = review_point(
        store, actor=ACTOR, point_id=point_id, phase="as_found", reviewed_on="2026-12-06"
    )
    assert [row.method for row in rows] == ["grubbs", "dixon"]
    assert [row.status for row in rows] == ["flagged", "flagged"]
    assert all(row.suspect_value == D("14.5") for row in rows)
    assert all(row.sample_size == 6 for row in rows)
    assert rows[0].critical_value == D("1.887")
    assert rows[1].critical_value == D("0.625")
    assert all(row.statistic > row.critical_value for row in rows)
    assert [row.id for row in open_reviews(store, job_id)] == [row.id for row in rows]
    assert get_review(store, rows[0].id).reviewed_by == ACTOR


def test_calm_replicates_clear(store: Store) -> None:
    job_id, point_id = _point_with(store, CALM)
    rows = review_point(
        store, actor=ACTOR, point_id=point_id, phase="as_found", reviewed_on="2026-12-06"
    )
    assert [row.status for row in rows] == ["clear", "clear"]
    assert open_reviews(store, job_id) == []
    listed = list_reviews(store, job_id=job_id, status="clear")
    assert [row.id for row in listed] == [rows[1].id, rows[0].id]


def test_review_refusals(store: Store) -> None:
    _job_id, point_id = _point_with(store, ("10.0", "10.1"))
    with pytest.raises(ValidationError, match="at least 3 replicates"):
        review_point(
            store, actor=ACTOR, point_id=point_id, phase="as_found", reviewed_on="2026-12-06"
        )
    _job2, identical_id = _point_with(store, ("10.0", "10.0", "10.0"), label="P2")
    with pytest.raises(ValidationError, match="identical"):
        review_point(
            store, actor=ACTOR, point_id=identical_id, phase="as_found", reviewed_on="2026-12-06"
        )
    with pytest.raises(ValidationError, match="phase"):
        review_point(
            store, actor=ACTOR, point_id=point_id, phase="during", reviewed_on="2026-12-06"
        )


def test_open_review_blocks_rerun(store: Store) -> None:
    _job_id, point_id = _point_with(store, WILD)
    review_point(store, actor=ACTOR, point_id=point_id, phase="as_found", reviewed_on="2026-12-06")
    with pytest.raises(ConflictError, match="already has an open outlier review"):
        review_point(
            store, actor=ACTOR, point_id=point_id, phase="as_found", reviewed_on="2026-12-07"
        )


def test_job_sweep_counts_skips(store: Store) -> None:
    job = make_job(store)
    wild = make_point(store, job.id, label="WILD")
    calm = make_point(store, job.id, label="CALM")
    few = make_point(store, job.id, label="FEW")
    same = make_point(store, job.id, label="SAME")
    for point, values in ((wild, WILD), (calm, CALM), (few, ("10.0",)), (same, ("9.0",) * 4)):
        _add_values(store, point.id, values)
    summary = review_job(
        store, actor=ACTOR, job_id=job.id, phase="as_found", reviewed_on="2026-12-06"
    )
    assert summary.points_reviewed == 2
    assert summary.skipped_insufficient == 1
    assert summary.skipped_identical == 1
    assert summary.skipped_open == 0
    assert summary.flagged == 2
    assert summary.clear == 2
    again = review_job(
        store, actor=ACTOR, job_id=job.id, phase="as_found", reviewed_on="2026-12-07"
    )
    assert again.skipped_open == 1
    assert again.points_reviewed == 1


def test_completion_gate_blocks_flagged_job(store: Store) -> None:
    job_id, point_id = _point_with(store, WILD)
    review_point(store, actor=ACTOR, point_id=point_id, phase="as_found", reviewed_on="2026-12-06")
    record_reading(store, actor=ACTOR, point_id=point_id, phase="as_found", value="10.0")
    record_reading(store, actor=ACTOR, point_id=point_id, phase="as_left", value="10.1")
    with pytest.raises(BlockedError, match="open outlier reviews"):
        complete_job(store, job_id)
    with pytest.raises(BlockedError, match=r"suspect 14\.5"):
        require_no_open_reviews(store, get_job(store, job_id))
