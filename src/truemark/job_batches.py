"""Batch job operations with partial-failure semantics.

A batch applies one operation — a lifecycle transition, a
technician assignment, or a promised-date change — to many jobs.
Each job is attempted inside its own savepoint, so one refused
job (wrong state, inactive technician, promise before receipt)
neither blocks nor rolls back the others. The batch record
keeps the per-job outcome and error, which is what an operator
needs to fix the failures and rerun only those.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.jobs import get_job
from truemark.specs import JobStatus
from truemark.store import Store
from truemark.technicians import get_technician
from truemark.validation import optional_text, require_choice, require_code

OPERATIONS = ("transition", "assign", "promise")


class JobBatch(NamedTuple):
    id: int
    code: str
    operation: str
    target_status: str
    technician_id: int | None
    promised_on: date | None
    created_on: date
    created_by: str
    run_on: date | None
    status: str
    succeeded: int
    failed: int
    note: str


class JobBatchItem(NamedTuple):
    id: int
    batch_id: int
    job_id: int
    position: int
    outcome: str
    error_code: str
    error_detail: str


BATCH_COLUMNS = (
    "id, code, operation, target_status, technician_id, promised_on, created_on, "
    "created_by, run_on, status, succeeded, failed, note"
)
ITEM_COLUMNS = "id, batch_id, job_id, position, outcome, error_code, error_detail"


def create_batch(
    store: Store,
    *,
    actor: str,
    code: str,
    operation: str,
    job_ids: list[int],
    created_on: str,
    target_status: str | None = None,
    technician_id: int | None = None,
    promised_on: str | None = None,
    note: str | None = None,
) -> JobBatch:
    cleaned = require_code("code", code)
    chosen = require_choice("operation", operation, OPERATIONS)
    day = parse_date("created_on", created_on)
    if not job_ids:
        raise ValidationError("a batch needs at least one job")
    if len(set(job_ids)) != len(job_ids):
        raise ValidationError("a batch cannot list the same job twice")
    if len(job_ids) > 500:
        raise ValidationError("a batch is limited to 500 jobs")
    target = ""
    promised: date | None = None
    if chosen == "transition":
        target = require_choice(
            "target_status", target_status or "", tuple(status.value for status in JobStatus)
        )
    elif chosen == "assign":
        if technician_id is None:
            raise ValidationError("assign batches need a technician")
    else:
        if promised_on is None:
            raise ValidationError("promise batches need a promised date")
        promised = parse_date("promised_on", promised_on)
    with store.mutation(actor) as actor:
        if technician_id is not None:
            get_technician(store, technician_id)
        for job_id in job_ids:
            get_job(store, job_id)
        batch_id = records.create_coded(
            store,
            actor,
            "job_batches",
            "job batch",
            "job_batch",
            cleaned,
            {
                "operation": chosen,
                "target_status": target,
                "technician_id": technician_id if chosen == "assign" else None,
                "promised_on": promised.isoformat() if promised else None,
                "created_on": day.isoformat(),
                "created_by": actor,
                "note": optional_text("note", note),
            },
            audit_action="job_batch.create",
        )
        for position, job_id in enumerate(job_ids, start=1):
            records.insert_fields(
                store,
                "job_batch_items",
                {"batch_id": batch_id, "job_id": job_id, "position": position},
            )
    return get_batch(store, batch_id)


def get_batch(store: Store, batch_id: int) -> JobBatch:
    return records.get_record(store, JobBatch, "job_batches", BATCH_COLUMNS, batch_id, "job batch")


def list_batches(
    store: Store,
    *,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[JobBatch]:
    records.validate_status("job batch", status, ("draft", "completed", "partial", "failed"))
    return records.list_filtered(
        store,
        JobBatch,
        "job_batches",
        BATCH_COLUMNS,
        [("status", status)],
        "created_on DESC, code",
        page=(limit, offset),
    )
