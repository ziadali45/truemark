"""Decision margins and risk summary."""

from helpers import ACTOR, make_job, make_point
from truemark.decision_detail import job_margins, job_risk_summary
from truemark.measurements import record_reading
from truemark.specs import CalibrationJob
from truemark.store import Store


def test_margins_for_completed_job(store: Store, completed_job: CalibrationJob) -> None:
    rows = job_margins(store, completed_job.id)
    assert len(rows) == 2
    by_phase = {row.phase: row for row in rows}
    assert by_phase["as_found"].risk == "failed"
    assert by_phase["as_left"].decision == "pass"
    assert all(row.tur is not None and row.tur > 0 for row in rows)
    summary = job_risk_summary(store, completed_job.id)
    assert summary.job_code == completed_job.code
    assert summary.points == 2
    assert summary.failed == 1


def test_borderline_point_flagged(store: Store) -> None:
    job = make_job(store)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.45")
    rows = job_margins(store, job.id)
    assert len(rows) == 1
    assert rows[0].risk in {"borderline", "indeterminate"}
    assert rows[0].margin_pct < 25
