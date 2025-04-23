from datetime import date

import pytest

from helpers import (
    ACTOR,
    make_completed_job,
    make_customer,
    make_instrument,
    make_job,
    make_standard,
    make_technician,
)
from truemark.decisions import DecisionRule
from truemark.errors import ConflictError, ExpiredStandardError, InvalidTransitionError
from truemark.jobs import assign_job, create_job, list_jobs
from truemark.jobs_lifecycle import set_decision_rule, transition_job
from truemark.specs import JobStatus
from truemark.store import Store


def test_job_lifecycle_happy_path(store: Store) -> None:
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


def test_illegal_transitions_refused_with_allowed_list(store: Store) -> None:
    job = make_job(store)
    with pytest.raises(InvalidTransitionError) as excinfo:
        transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED)
    assert excinfo.value.code == "invalid_transition"
    assert excinfo.value.exit_code == 1
    assert "scheduled" in str(excinfo.value)


def test_terminal_job_cannot_move_or_be_assigned(store: Store) -> None:
    job = make_job(store)
    transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.CANCELLED)
    with pytest.raises(InvalidTransitionError, match="terminal"):
        transition_job(store, actor=ACTOR, job_id=job.id, target=JobStatus.SCHEDULED)
    tech = make_technician(store, "T02")
    with pytest.raises(InvalidTransitionError):
        assign_job(store, actor=ACTOR, job_id=job.id, technician_id=tech.id)


def test_completion_requires_technician_and_standard(store: Store) -> None:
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


def test_expired_standard_blocks_creation_and_completion(store: Store) -> None:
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


def test_duplicate_code_and_list_filter(store: Store) -> None:
    job = make_job(store)
    with pytest.raises(ConflictError):
        make_job(store)
    assert [j.code for j in list_jobs(store, status=JobStatus.RECEIVED)] == [job.code]
    assert list_jobs(store, status=JobStatus.COMPLETED) == []


def test_decision_rule_defaults_and_changes_while_open(store: Store) -> None:
    job = make_job(store)
    assert job.decision_rule == "guard_band"
    changed = set_decision_rule(store, actor=ACTOR, job_id=job.id, rule=DecisionRule.SIMPLE)
    assert changed.decision_rule == "simple"
    with pytest.raises(ConflictError, match="already uses"):
        set_decision_rule(store, actor=ACTOR, job_id=job.id, rule=DecisionRule.SIMPLE)
    audit = store.list_audit(entity_type="job", entity_id=job.id)
    assert audit[0].action == "job.decision_rule"
    assert audit[0].detail == "guard_band -> simple"


def test_decision_rule_frozen_after_completion(store: Store) -> None:
    job = make_completed_job(store)
    with pytest.raises(InvalidTransitionError, match="frozen"):
        set_decision_rule(store, actor=ACTOR, job_id=job.id, rule=DecisionRule.SIMPLE)
