"""Per-job guard-band alpha comparison rows and summary."""

from decimal import Decimal
from pathlib import Path

import pytest

from helpers import (
    ACTOR,
    add_point_cli,
    cli_exit,
    cli_json,
    create_job_cli,
    make_completed_job,
    make_job,
    make_point,
    quiet,
    record_cli,
)
from truemark.errors import NotFoundError, ValidationError
from truemark.guard_band_report import job_guard_band_rows, job_guard_band_summary
from truemark.guard_bands import alpha_level
from truemark.measurements import record_reading
from truemark.store import Store


def test_borderline_job_flips_as_alpha_tightens(store: Store) -> None:
    job = make_job(store)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.9")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.43")
    rows = job_guard_band_rows(store, job.id)
    assert len(rows) == 5
    assert [row.decision for row in rows] == ["pass"] + ["indeterminate"] * 4
    assert {row.phase for row in rows} == {"as_left"}
    summary = job_guard_band_summary(store, job.id)
    assert [row.overall for row in summary] == ["pass"] + ["indeterminate"] * 4
    assert summary[0].passed == 1
    assert summary[-1].indeterminate == 1
    assert summary[-1].label == "0.1% false-accept risk"


def test_completed_job_passes_at_every_alpha(store: Store) -> None:
    job = make_completed_job(store)
    summary = job_guard_band_summary(store, job.id)
    assert {row.overall for row in summary} == {"pass"}
    rows = job_guard_band_rows(store, job.id, alphas=(alpha_level(Decimal("0.05")),))
    assert len(rows) == 1
    assert rows[0].specific_risk_pct is not None
    assert rows[0].acceptance_high == Decimal("10.5") - rows[0].guard_width


def test_unmeasured_point_is_indeterminate_at_every_alpha(store: Store) -> None:
    job = make_job(store)
    make_point(store, job.id)
    rows = job_guard_band_rows(store, job.id)
    assert {row.phase for row in rows} == {"unmeasured"}
    assert {row.decision for row in rows} == {"indeterminate"}
    assert all(row.measured is None and row.specific_risk_pct is None for row in rows)
    assert {row.overall for row in job_guard_band_summary(store, job.id)} == {"indeterminate"}


def test_job_without_points_summarises_indeterminate(store: Store) -> None:
    job = make_job(store)
    assert job_guard_band_rows(store, job.id) == []
    summary = job_guard_band_summary(store, job.id)
    assert {row.points for row in summary} == {0}
    assert {row.overall for row in summary} == {"indeterminate"}


def test_guard_band_report_refusals(store: Store) -> None:
    job = make_job(store)
    make_point(store, job.id)
    level = alpha_level(Decimal("0.05"))
    with pytest.raises(ValidationError):
        job_guard_band_rows(store, job.id, alphas=())
    with pytest.raises(ValidationError):
        job_guard_band_summary(store, job.id, alphas=(level, level))
    with pytest.raises(NotFoundError):
        job_guard_band_rows(store, 999)
    with pytest.raises(ValidationError):
        job_guard_band_rows(store, job.id, coverage_factor=Decimal("0"))


def test_guard_band_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    assert quiet(capsys, create_job_cli(db)) == 0
    assert quiet(capsys, add_point_cli(db)) == 0
    assert quiet(capsys, record_cli(db, "as_found", "10.9")) == 0
    assert quiet(capsys, record_cli(db, "as_left", "10.43")) == 0
    rows = cli_json(db, capsys, "job", "guard-bands", "1")
    assert [row["decision"] for row in rows] == ["pass"] + ["indeterminate"] * 4
    one = cli_json(db, capsys, "job", "guard-bands", "1", "--alpha", "10%")
    assert len(one) == 1 and one[0]["decision"] == "pass"
    summary = cli_json(db, capsys, "job", "guard-band-summary", "1")
    assert [row["overall"] for row in summary] == ["pass"] + ["indeterminate"] * 4
    strict = cli_json(db, capsys, "job", "guard-band-summary", "1", "--alpha", "0.001")
    assert strict[0]["overall"] == "indeterminate"
    assert cli_exit(db, capsys, "job", "guard-bands", "1", "--alpha", "3%") == 2
    bad_k = ("job", "guard-bands", "1", "--coverage-factor", "0")
    assert cli_exit(db, capsys, *bad_k) == 2
    assert cli_exit(db, capsys, "job", "guard-bands", "99") == 2
