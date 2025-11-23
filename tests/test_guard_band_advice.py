"""Guard-band headroom and advice: what would have to change."""

from decimal import Decimal

import pytest

from helpers import ACTOR, make_completed_job, make_job, make_point
from truemark.errors import ValidationError
from truemark.guard_band_advice import job_guard_band_headroom, max_uncertainty_for_pass
from truemark.guard_bands import alpha_level
from truemark.measurements import record_reading
from truemark.store import Store


def _borderline(store: Store) -> int:
    job = make_job(store)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.9")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.43")
    return job.id


def test_max_uncertainty_for_pass() -> None:
    level = alpha_level(Decimal("0.025"))
    ceiling = max_uncertainty_for_pass(Decimal("0.07"), level)
    assert ceiling is not None
    assert ceiling == Decimal("2") * Decimal("0.07") / Decimal("1.9600")
    assert max_uncertainty_for_pass(Decimal("0"), level) == 0
    assert max_uncertainty_for_pass(Decimal("-0.01"), level) is None
    with pytest.raises(ValidationError):
        max_uncertainty_for_pass(Decimal("0.1"), level, coverage_factor=Decimal("0"))


def test_headroom_rows_name_the_action(store: Store) -> None:
    rows = job_guard_band_headroom(store, _borderline(store))
    assert len(rows) == 5
    assert rows[0].action == "passes at this alpha"
    assert rows[0].headroom is not None and rows[0].headroom > 0
    assert rows[-1].action == "reduce uncertainty or accept a looser alpha"
    assert rows[-1].headroom is not None and rows[-1].headroom < 0
    assert rows[-1].max_uncertainty is not None
    assert rows[-1].max_uncertainty < rows[-1].uncertainty


def test_headroom_for_outside_and_unmeasured_points(store: Store) -> None:
    job = make_job(store)
    outside = make_point(store, job.id, label="OUT")
    record_reading(store, actor=ACTOR, point_id=outside.id, phase="as_found", value="11")
    make_point(store, job.id, label="WAIT")
    rows = job_guard_band_headroom(store, job.id, alphas=(alpha_level(Decimal("0.05")),))
    by_label = {row.label: row for row in rows}
    assert by_label["OUT"].max_uncertainty is None
    assert "adjust the reading" in by_label["OUT"].action
    assert by_label["WAIT"].action == "record a reading"
    assert by_label["WAIT"].phase == "unmeasured"


def test_headroom_completed_job_passes_everywhere(store: Store) -> None:
    job = make_completed_job(store)
    rows = job_guard_band_headroom(store, job.id)
    assert {row.action for row in rows} == {"passes at this alpha"}
    assert all(row.headroom is not None and row.headroom > 0 for row in rows)
