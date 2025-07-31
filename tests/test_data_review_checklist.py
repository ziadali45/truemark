"""Checklist lines computed from points, standard and nonconformances."""

from datetime import date

from helpers import make_customer, make_instrument, make_job, make_nonconformance, make_standard
from test_data_reviews import awaiting_job
from truemark.data_review_checklist import review_checklist
from truemark.data_reviews import submit_review
from truemark.jobs import create_job
from truemark.jobs_lifecycle import transition_job
from truemark.measurements import add_point
from truemark.specs import JobStatus
from truemark.store import Store


def _submit(store: Store, job_id: int, on: str = "2026-12-10") -> int:
    return submit_review(store, actor="alice", job_id=job_id, reviewer="bob", on=on).id


def test_ready_when_points_standard_and_people_line_up(store: Store) -> None:
    check = review_checklist(store, _submit(store, awaiting_job(store)))
    assert check.ready and check.problems == "" and check.points_complete
    assert (check.points_total, check.points_measured) == (1, 1)
    assert check.uncertainty_present and check.standard_valid and check.technician_assigned


def test_unmeasured_point_and_zero_uncertainty_block(store: Store) -> None:
    job_id = awaiting_job(store, measured=False)
    add_point(
        store,
        actor="alice",
        job_id=job_id,
        label="P2",
        nominal="20",
        unit="mm",
        tolerance_plus="0.5",
        tolerance_minus="0.5",
        uncertainty="0",
    )
    check = review_checklist(store, _submit(store, job_id))
    assert not check.ready and not check.points_complete and not check.uncertainty_present
    assert "2 of 2 points lack readings" in check.problems
    assert "no positive uncertainty" in check.problems


def test_standard_expiring_before_submission_fails(store: Store) -> None:
    standard = make_standard(store, code="STD-SHORT", expires="2026-12-05")
    job = make_job(store, code="JOB-EXP", standard=standard)
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor="alice", job_id=job.id, target=target)
    review_id = _submit(store, job.id)
    check = review_checklist(store, review_id)
    assert not check.standard_valid and check.standard_code == "STD-SHORT"
    assert "was not usable" in check.problems
    assert review_checklist(store, review_id, on=date(2026, 12, 3)).standard_valid


def test_bare_job_reports_every_missing_piece(store: Store) -> None:
    instrument = make_instrument(store, make_customer(store).id)
    job = create_job(
        store, actor="alice", code="JOB-BARE", instrument_id=instrument.id, received_on="2026-12-01"
    )
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor="alice", job_id=job.id, target=target)
    make_nonconformance(store, job.id)
    check = review_checklist(store, _submit(store, job.id))
    assert check.open_nonconformances == 1 and not check.ready
    for fragment in ("no measurement points", "no reference standard", "no technician", "open"):
        assert fragment in check.problems
