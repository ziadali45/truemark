"""Batch job operations: creation rules and partial-failure runs."""

from typing import Any

import pytest

from helpers import ACTOR, make_completed_job, make_job, make_technician
from truemark.errors import BlockedError, ValidationError
from truemark.job_batch_run import batch_summary, list_items, run_batch
from truemark.job_batches import JobBatch, create_batch, get_batch, list_batches
from truemark.jobs import get_job
from truemark.specs import JobStatus
from truemark.store import Store


def make_batch(store: Store, code: str, operation: str, job_ids: list[int], **kw: Any) -> JobBatch:
    return create_batch(
        store,
        actor=ACTOR,
        code=code,
        operation=operation,
        job_ids=job_ids,
        created_on="2026-12-16",
        **kw,
    )


def transition_batch(store: Store, job_ids: list[int]) -> int:
    return make_batch(store, "BATCH-1", "transition", job_ids, target_status="scheduled").id


def test_create_batch_validation(store: Store) -> None:
    job = make_job(store)
    bad = [
        ("transition", [], {"target_status": "scheduled"}),
        ("transition", [job.id, job.id], {"target_status": "scheduled"}),
        ("assign", [job.id], {}),
        ("promise", [job.id], {}),
    ]
    for operation, job_ids, kw in bad:
        with pytest.raises(ValidationError):
            make_batch(store, "B-0", operation, job_ids, **kw)
    batch_id = transition_batch(store, [job.id])
    assert get_batch(store, batch_id).status == "draft"
    assert [item.outcome for item in list_items(store, batch_id)] == ["pending"]
    assert [batch.code for batch in list_batches(store, status="draft")] == ["BATCH-1"]


def test_transition_batch_partial_failure(store: Store) -> None:
    ready = make_job(store, code="JOB-READY")
    done = make_completed_job(store, code="JOB-DONE")
    batch_id = transition_batch(store, [ready.id, done.id])
    ran = run_batch(store, actor=ACTOR, batch_id=batch_id, run_on="2026-12-17")
    assert (ran.status, ran.succeeded, ran.failed) == ("partial", 1, 1)
    assert get_job(store, ready.id).status is JobStatus.SCHEDULED
    assert get_job(store, done.id).status is JobStatus.COMPLETED
    items = list_items(store, batch_id)
    assert items[0].outcome == "succeeded" and items[0].error_code == ""
    assert items[1].outcome == "failed" and items[1].error_code == "invalid_transition"
    summary = batch_summary(store, batch_id)
    assert (summary.total, summary.succeeded, summary.failed, summary.pending) == (2, 1, 1, 0)
    with pytest.raises(BlockedError):
        run_batch(store, actor=ACTOR, batch_id=batch_id, run_on="2026-12-18")


def test_assign_and_promise_batches(store: Store) -> None:
    first = make_job(store, code="JOB-A")
    second = make_job(store, code="JOB-B")
    technician = make_technician(store, code="T-LEAD", level=5)
    assign = make_batch(
        store, "BATCH-ASSIGN", "assign", [first.id, second.id], technician_id=technician.id
    )
    ran = run_batch(store, actor=ACTOR, batch_id=assign.id, run_on="2026-12-17")
    assert ran.status == "completed" and ran.succeeded == 2
    assert get_job(store, first.id).technician_id == technician.id
    promise = make_batch(
        store, "BATCH-PROMISE", "promise", [first.id, second.id], promised_on="2026-11-30"
    )
    ran = run_batch(store, actor=ACTOR, batch_id=promise.id, run_on="2026-12-17")
    assert ran.status == "failed" and ran.failed == 2
    assert {item.error_code for item in list_items(store, promise.id)} == {"validation_error"}
    later = make_batch(store, "BATCH-LATER", "promise", [first.id], promised_on="2026-12-20")
    run_batch(store, actor=ACTOR, batch_id=later.id, run_on="2026-12-17")
    promised = get_job(store, first.id).promised_on
    assert promised is not None and promised.isoformat() == "2026-12-20"
