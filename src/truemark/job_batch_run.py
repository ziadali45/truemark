"""Running a job batch: each item succeeds or fails on its own.

The run holds one outer transaction for the batch bookkeeping,
but every job operation runs inside its own savepoint. A refused
job rolls back only itself — including any audit entry it wrote
before refusing — while jobs already accepted stay accepted.
The item row then records the stable error code and detail, so
the operator can see exactly which jobs need attention and why.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, TruemarkError, ValidationError
from truemark.job_batches import ITEM_COLUMNS, JobBatch, JobBatchItem, get_batch
from truemark.jobs import assign_job, get_job
from truemark.jobs_lifecycle import transition_job
from truemark.specs import JobStatus
from truemark.store import Store


class BatchSummary(NamedTuple):
    batch_id: int
    code: str
    operation: str
    status: str
    total: int
    succeeded: int
    failed: int
    pending: int


def list_items(store: Store, batch_id: int) -> list[JobBatchItem]:
    get_batch(store, batch_id)
    rows = store.query_all(
        f"SELECT {ITEM_COLUMNS} FROM job_batch_items WHERE batch_id = ? ORDER BY position",
        (batch_id,),
    )
    return [records.from_row(JobBatchItem, row) for row in rows]


def _apply(store: Store, actor: str, batch: JobBatch, job_id: int, run_day: date) -> None:
    if batch.operation == "transition":
        transition_job(
            store, actor=actor, job_id=job_id, target=JobStatus(batch.target_status), on=run_day
        )
    elif batch.operation == "assign":
        assign_job(store, actor=actor, job_id=job_id, technician_id=batch.technician_id)
    else:
        job = get_job(store, job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise BlockedError(f"job {job.code} is {job.status.value}; promise is frozen")
        if batch.promised_on is not None and batch.promised_on < job.received_on:
            raise ValidationError(
                f"promised date {batch.promised_on} is before job {job.code} "
                f"was received {job.received_on}"
            )
        records.update_fields(
            store,
            "calibration_jobs",
            job_id,
            {"promised_on": batch.promised_on.isoformat() if batch.promised_on else None},
        )
        records.audit_change(
            store, actor, "job.promise", "job", job_id, f"{job.code} promised {batch.promised_on}"
        )


def run_batch(store: Store, *, actor: str, batch_id: int, run_on: str) -> JobBatch:
    day = parse_date("run_on", run_on)
    batch = get_batch(store, batch_id)
    if batch.status != "draft":
        raise BlockedError(f"batch {batch.code} already ran with status {batch.status}")
    items = list_items(store, batch_id)
    succeeded = 0
    failed = 0
    with store.mutation(actor) as actor:
        for item in items:
            try:
                with store.savepoint():
                    _apply(store, actor, batch, item.job_id, day)
            except TruemarkError as error:
                failed += 1
                outcome, code, detail = "failed", error.code, str(error)
            else:
                succeeded += 1
                outcome, code, detail = "succeeded", "", ""
            records.update_fields(
                store,
                "job_batch_items",
                item.id,
                {"outcome": outcome, "error_code": code, "error_detail": detail},
            )
        status = "completed" if failed == 0 else "failed" if succeeded == 0 else "partial"
        records.update_fields(
            store,
            "job_batches",
            batch_id,
            {"run_on": day.isoformat(), "status": status, "succeeded": succeeded, "failed": failed},
        )
        records.audit_change(
            store,
            actor,
            "job_batch.run",
            "job_batch",
            batch_id,
            f"{batch.code} {status}: {succeeded} succeeded, {failed} failed",
        )
    return get_batch(store, batch_id)


def batch_summary(store: Store, batch_id: int) -> BatchSummary:
    batch = get_batch(store, batch_id)
    items = list_items(store, batch_id)
    counts = {"succeeded": 0, "failed": 0, "pending": 0, "skipped": 0}
    for item in items:
        counts[item.outcome] = counts.get(item.outcome, 0) + 1
    return BatchSummary(
        batch_id=batch.id,
        code=batch.code,
        operation=batch.operation,
        status=batch.status,
        total=len(items),
        succeeded=counts["succeeded"],
        failed=counts["failed"],
        pending=counts["pending"],
    )
