"""Guard-band headroom and advice: what would have to change."""

from decimal import Decimal
from pathlib import Path

import pytest

from helpers import (
    ACTOR,
    cli_exit,
    cli_json,
    make_completed_job,
    make_job,
    make_point,
    seed_borderline_cli,
)
from truemark.errors import ValidationError
from truemark.guard_band_advice import (
    job_guard_band_advice,
    job_guard_band_headroom,
    max_uncertainty_for_pass,
    parse_alpha_choice,
)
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


def test_advice_for_borderline_job(store: Store) -> None:
    advice = job_guard_band_advice(store, _borderline(store))
    assert advice.strictest_passing_alpha == Decimal("0.10")
    assert advice.first_nonpassing_alpha == Decimal("0.05")
    assert advice.flipping_points == 1
    assert advice.riskiest_point == "P1"
    assert advice.riskiest_risk_pct is not None and advice.riskiest_risk_pct > 1
    assert "passes down to alpha 0.10" in advice.recommendation
    assert advice.recorded_rule == "guard_band"


def test_advice_for_completed_and_unmeasured_jobs(store: Store) -> None:
    done = job_guard_band_advice(store, make_completed_job(store).id)
    assert done.strictest_passing_alpha == Decimal("0.001")
    assert done.first_nonpassing_alpha is None
    assert done.flipping_points == 0
    assert "every supported alpha" in done.recommendation
    waiting = make_job(store, code="JOB-WAIT")
    make_point(store, waiting.id)
    advice = job_guard_band_advice(store, waiting.id)
    assert advice.strictest_passing_alpha is None
    assert advice.riskiest_point is None
    assert "indeterminate at every alpha" in advice.recommendation


def test_advice_for_failing_job(store: Store) -> None:
    job = make_job(store)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="11")
    advice = job_guard_band_advice(store, job.id)
    assert advice.strictest_passing_alpha is None
    assert "fails at some alpha" in advice.recommendation


def test_parse_alpha_choice() -> None:
    assert parse_alpha_choice(None) is None
    assert parse_alpha_choice("") is None
    chosen = parse_alpha_choice("5%")
    assert chosen is not None and chosen[0].alpha == Decimal("0.05")
    with pytest.raises(ValidationError):
        parse_alpha_choice("3%")


def test_guard_band_advice_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    seed_borderline_cli(db, capsys)
    advice = cli_json(db, capsys, "job", "guard-band-advice", "1")
    assert advice["strictest_passing_alpha"] == "0.1"
    assert advice["flipping_points"] == 1
    assert advice["riskiest_point"] == "P1"
    rows = cli_json(db, capsys, "job", "guard-band-headroom", "1", "--alpha", "0.1%")
    assert len(rows) == 1
    assert rows[0]["action"] == "reduce uncertainty or accept a looser alpha"
    assert cli_exit(db, capsys, "job", "guard-band-advice", "99") == 2
    assert cli_exit(db, capsys, "job", "guard-band-headroom", "1", "--alpha", "3%") == 2
