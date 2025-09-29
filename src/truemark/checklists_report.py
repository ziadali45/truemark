"""Checklist progress, the completion gate, and open-work reporting."""

from datetime import date
from typing import NamedTuple

from truemark.checklists import JobChecklist, get_template, job_row, list_steps
from truemark.checklists_execution import list_signoffs, required_outstanding
from truemark.dates import parse_date
from truemark.errors import ChecklistIncompleteError
from truemark.records import from_row
from truemark.store import Store

_JOB_COLUMNS = "id, job_id, template_id, status, started_by, started_on, completed_on"


class ChecklistProgress(NamedTuple):
    job_checklist_id: int
    job_id: int
    job_code: str
    template_code: str
    status: str
    required_steps: int
    outstanding_steps: int
    failed_steps: int
    next_step: str
    started_on: date


def job_checklists(store: Store, job_id: int) -> list[JobChecklist]:
    job_row(store, job_id)
    rows = store.query_all(
        f"SELECT {_JOB_COLUMNS} FROM job_checklists WHERE job_id = ? ORDER BY id",
        (job_id,),
    )
    return [from_row(JobChecklist, row) for row in rows]


def progress_for(store: Store, checklist: JobChecklist) -> ChecklistProgress:
    job_code, _status, _procedure = job_row(store, checklist.job_id)
    steps = list_steps(store, checklist.template_id)
    outstanding = required_outstanding(store, checklist)
    failed = sum(1 for signoff in list_signoffs(store, checklist.id) if signoff.result == "fail")
    return ChecklistProgress(
        job_checklist_id=checklist.id,
        job_id=checklist.job_id,
        job_code=job_code,
        template_code=get_template(store, checklist.template_id).code,
        status=checklist.status,
        required_steps=sum(1 for step in steps if step.required),
        outstanding_steps=len(outstanding),
        failed_steps=failed,
        next_step=outstanding[0].title if outstanding else "",
        started_on=checklist.started_on,
    )


def job_progress(store: Store, job_id: int) -> list[ChecklistProgress]:
    return [progress_for(store, checklist) for checklist in job_checklists(store, job_id)]


def open_checklists(store: Store, *, as_of: str | None = None) -> list[ChecklistProgress]:
    """Every open checklist, oldest first: the bench's unfinished steps."""
    if as_of is not None:
        parse_date("as_of", as_of)
    rows = store.query_all(
        f"SELECT {_JOB_COLUMNS} FROM job_checklists WHERE status = 'open' ORDER BY started_on, id"
    )
    return [progress_for(store, from_row(JobChecklist, row)) for row in rows]


def require_checklists_complete(store: Store, job_id: int, job_code: str) -> str:
    """Refuse job completion while required steps are unsigned/failed.

    Jobs with no started checklist are unchecked (templates created
    after a procedure was applied bind only once started); a started
    checklist binds until every required step is pass or na.
    """
    problems = []
    completed = []
    for progress in job_progress(store, job_id):
        if progress.outstanding_steps:
            problems.append(
                f"{progress.template_code}: {progress.outstanding_steps} required"
                f" step(s) outstanding, next '{progress.next_step}'"
            )
        else:
            completed.append(progress.template_code)
    if problems:
        raise ChecklistIncompleteError(
            f"job {job_code} cannot complete: execution checklist incomplete"
            f" ({'; '.join(problems)})"
        )
    return f" (checklists complete: {', '.join(completed)})" if completed else ""
