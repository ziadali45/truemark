from datetime import date

import pytest

from helpers import (
    ACTOR,
    make_customer,
    make_instrument,
    make_job,
    make_standard,
    make_store,
    make_technician,
)
from truemark.errors import ConflictError, ExpiredStandardError, InvalidTransitionError
from truemark.jobs import assign_job, create_job, list_jobs, transition_job
from truemark.specs import JobStatus


def test_job_lifecycle_happy_path() -> None:
    store = make_store()
    job = make_job(store)
    assert job.status is JobStatus.RECEIVED
    for target in (
        JobStatus.SCHEDULED,
        JobStatus.IN_PROGRESS,
        JobStatus.AWAITING_REVIEW,
    ):
        job = transition_job(store, actor=ACTOR, job_id=job.id, target=target)
    job = transition_job(
        store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
    )
    assert job.status is JobStatus.COMPLETED
    assert job.completed_on == date(2026, 12, 10)
    actions = [e.action for e in store.list_audit(entity_type="job")]
    assert "job.completed" in actions


def test_illegal_transitions_refused_with_allowed_list() -> None:
    store = make_store()
    job = make_job(store)
    with pytest.raises(InvalidTransitionError) as excinfo:
        transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED)
    assert excinfo.value.code == "invalid_transition"
    assert excinfo.value.exit_code == 1
    assert "scheduled" in str(excinfo.value)


def test_terminal_job_cannot_move_or_be_assigned() -> None:
    store = make_store()
    job = make_job(store)
    transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.CANCELLED)
    with pytest.raises(InvalidTransitionError, match="terminal"):
        transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.SCHEDULED)
    tech = make_technician(store, "T02")
    with pytest.raises(InvalidTransitionError):
        assign_job(store, actor=ACTOR, job_id=job.id, technician_id=tech.id)


def test_completion_requires_technician_and_standard() -> None:
    store = make_store()
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    job = create_job(
        store,
        actor=ACTOR,
        code="JOB-X",
        instrument_id=instrument.id,
        received_on="2026-12-01",
        price_cents=15000,
    )
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job.id, target=target)
    with pytest.raises(InvalidTransitionError, match="no technician"):
        transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED)
    tech = make_technician(store)
    assign_job(store, actor=ACTOR, job_id=job.id, technician_id=tech.id)
    with pytest.raises(InvalidTransitionError, match="no reference standard"):
        transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED)


def test_expired_standard_blocks_creation_and_completion() -> None:
    store = make_store()
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    standard = make_standard(store, expires="2026-12-31")
    with pytest.raises(ExpiredStandardError):
        create_job(
            store,
            actor=ACTOR,
            code="JOB-LATE",
            instrument_id=instrument.id,
            received_on="2027-01-05",
            standard_id=standard.id,
        )
    job = make_job(store, standard=standard)
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job.id, target=target)
    with pytest.raises(ExpiredStandardError):
        transition_job(
            store,
            actor=ACTOR,
            job_id=job.id,
            target=JobStatus.COMPLETED,
            on=date(2027, 1, 5),
        )


def test_duplicate_code_and_list_filter() -> None:
    store = make_store()
    job = make_job(store)
    with pytest.raises(ConflictError):
        make_job(store)
    assert [j.code for j in list_jobs(store, status=JobStatus.RECEIVED)] == [job.code]
    assert list_jobs(store, status=JobStatus.COMPLETED) == []
