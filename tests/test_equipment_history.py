"""Equipment calibration history analytics."""

from datetime import date

import pytest

from helpers import ACTOR, complete_job, make_customer, make_instrument
from truemark import equipment_history as history
from truemark.certificates import issue_certificate
from truemark.errors import ValidationError
from truemark.jobs import create_job
from truemark.specs import CalibrationJob
from truemark.store import Store


def _certified(store: Store, job: CalibrationJob, number: str) -> None:
    issue_certificate(store, actor=ACTOR, job_id=job.id, number=number, issued_on="2026-12-11")


def test_instrument_stats_from_history(store: Store, completed_job: CalibrationJob) -> None:
    _certified(store, completed_job, "CERT-1")
    stats = history.instrument_stats(store, completed_job.instrument_id, as_of="2027-01-15")
    assert stats.jobs_total == 1 and stats.jobs_completed == 1
    assert stats.certificates == 1 and stats.passed == 1 and stats.failed == 0
    assert stats.pass_rate_pct == 100
    assert stats.mean_gap_days is None and stats.longest_gap_days is None
    assert stats.next_due_on is not None and stats.days_to_due is not None
    assert stats.days_to_due > 300


def test_fleet_summary_and_due_risk(store: Store, completed_job: CalibrationJob) -> None:
    _certified(store, completed_job, "CERT-1")
    customer = make_customer(store, code="OTHER")
    make_instrument(store, customer.id, code="CAL-9", instrument_type="micrometer")
    summary = history.fleet_summary(store, as_of="2027-01-15")
    assert summary.instruments_active == 2 and summary.instruments_retired == 0
    assert summary.overdue == 0 and summary.certificates == 1
    assert summary.pass_rate_pct == 100
    later = history.fleet_summary(store, as_of="2028-06-01")
    assert later.overdue == 2
    risk = history.due_risk(store, as_of="2028-06-01")
    assert {row.code for row in risk} == {"INST-JOB-1", "CAL-9"}
    assert all(row.days_to_due < 0 for row in risk)
    soon = history.due_risk(store, as_of="2027-01-15", within_days=30)
    assert [row.code for row in soon] == ["CAL-9"] and soon[0].days_to_due == 16
    with pytest.raises(ValidationError, match="within_days"):
        history.due_risk(store, as_of="2027-01-15", within_days=-1)


def test_gap_leaders_need_two_calibrations(store: Store, completed_job: CalibrationJob) -> None:
    assert history.gap_leaders(store) == []
    again = create_job(
        store,
        actor=ACTOR,
        code="JOB-AGAIN",
        instrument_id=completed_job.instrument_id,
        received_on="2027-06-01",
        technician_id=completed_job.technician_id,
        standard_id=completed_job.standard_id,
    )
    complete_job(store, again.id, on=date(2027, 6, 10))
    leaders = history.gap_leaders(store)
    assert len(leaders) == 1
    assert leaders[0].calibrations == 2
    assert leaders[0].longest_gap_days == leaders[0].mean_gap_days == 182
    stats = history.instrument_stats(store, completed_job.instrument_id, as_of="2027-06-15")
    assert stats.mean_gap_days == 182 and stats.jobs_completed == 2
    with pytest.raises(ValidationError, match="limit must be between"):
        history.gap_leaders(store, limit=0)


def test_result_mix_and_type_summary(store: Store, completed_job: CalibrationJob) -> None:
    _certified(store, completed_job, "CERT-1")
    mix = history.result_mix(store, start="2026-12-01", end="2026-12-31")
    assert (mix.certificates, mix.passed, mix.failed, mix.indeterminate) == (1, 1, 0, 0)
    assert mix.pass_rate_pct == 100
    empty = history.result_mix(store, start="2025-01-01", end="2025-01-31")
    assert empty.certificates == 0 and empty.pass_rate_pct is None
    with pytest.raises(ValidationError, match=r"end .* precedes"):
        history.result_mix(store, start="2027-02-01", end="2027-01-01")
    types = history.type_summary(store, as_of="2027-01-15")
    assert types[0].instrument_type == "caliper"
    assert types[0].instruments == 1 and types[0].certificates == 1
    assert types[0].overdue == 0 and types[0].pass_rate_pct == 100
