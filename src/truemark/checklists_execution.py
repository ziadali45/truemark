"""Checklist execution: ordered step sign-off during a job."""

from datetime import date
from typing import NamedTuple

from truemark.checklists import (
    ChecklistStep,
    JobChecklist,
    get_job_checklist,
    get_step,
    job_row,
    list_steps,
)
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.records import audit_change, from_row, get_record, insert_fields, update_fields
from truemark.store import Store
from truemark.validation import optional_text, require_choice

_SIGNOFF_COLUMNS = "id, job_checklist_id, step_id, result, signed_by, signed_on, note"
RESULTS = ("pass", "fail", "na")


class ChecklistSignoff(NamedTuple):
    id: int
    job_checklist_id: int
    step_id: int
    result: str
    signed_by: str
    signed_on: date
    note: str


def list_signoffs(store: Store, job_checklist_id: int) -> list[ChecklistSignoff]:
    get_job_checklist(store, job_checklist_id)
    rows = store.query_all(
        f"SELECT {_SIGNOFF_COLUMNS} FROM job_checklist_signoffs"
        " WHERE job_checklist_id = ? ORDER BY step_id",
        (job_checklist_id,),
    )
    return [from_row(ChecklistSignoff, row) for row in rows]


def required_outstanding(store: Store, checklist: JobChecklist) -> list[ChecklistStep]:
    """Required steps not yet signed pass/na, in template order."""
    signed = {signoff.step_id: signoff.result for signoff in list_signoffs(store, checklist.id)}
    return [
        step
        for step in list_steps(store, checklist.template_id)
        if step.required and signed.get(step.id) not in ("pass", "na")
    ]


def _refresh_status(store: Store, checklist: JobChecklist, on: date) -> None:
    outstanding = required_outstanding(store, checklist)
    if outstanding:
        update_fields(
            store,
            "job_checklists",
            checklist.id,
            {"status": "open", "completed_on": None},
        )
    else:
        update_fields(
            store,
            "job_checklists",
            checklist.id,
            {"status": "completed", "completed_on": on.isoformat()},
        )


def sign_step(
    store: Store,
    *,
    actor: str,
    job_checklist_id: int,
    step_id: int,
    result: str,
    on: str,
    note: str = "",
) -> ChecklistSignoff:
    """Sign one step off, in order; re-signing corrects the record.

    Earlier required steps must already be pass/na, so a checklist
    cannot be signed from the bottom up. Fail and not-applicable
    both demand a note: the reason is the evidence.
    """
    result = require_choice("result", result, RESULTS)
    note = optional_text("note", note)
    if result in ("fail", "na") and not note:
        raise ValidationError(f"a {result} sign-off requires a note")
    signed_on = parse_date("on", on)
    with store.mutation(actor) as actor:
        checklist = get_job_checklist(store, job_checklist_id)
        job_code, status, _procedure = job_row(store, checklist.job_id)
        if status in ("completed", "cancelled"):
            raise BlockedError(f"job {job_code} is {status}; sign-offs are frozen")
        if signed_on < checklist.started_on:
            raise ValidationError(
                f"signed_on {signed_on} is before checklist start {checklist.started_on}"
            )
        step = get_step(store, step_id)
        if step.template_id != checklist.template_id:
            raise BlockedError(
                f"step {step.title!r} does not belong to checklist {job_checklist_id}"
            )
        earlier = [
            item for item in required_outstanding(store, checklist) if item.position < step.position
        ]
        if earlier:
            raise BlockedError(f"step '{earlier[0].title}' must be signed before '{step.title}'")
        existing = store.query_one(
            "SELECT id, result FROM job_checklist_signoffs"
            " WHERE job_checklist_id = ? AND step_id = ?",
            (job_checklist_id, step_id),
        )
        fields = {
            "result": result,
            "signed_by": actor,
            "signed_on": signed_on.isoformat(),
            "note": note,
        }
        if existing is None:
            signoff_id = insert_fields(
                store,
                "job_checklist_signoffs",
                {"job_checklist_id": job_checklist_id, "step_id": step_id, **fields},
            )
            detail = f"{job_code}:{step.title}={result}"
        else:
            signoff_id = int(existing["id"])
            update_fields(store, "job_checklist_signoffs", signoff_id, fields)
            detail = f"{job_code}:{step.title}={existing['result']}->{result}"
        audit_change(store, actor, "job_checklist.sign", "job", checklist.job_id, detail)
        _refresh_status(store, checklist, signed_on)
    return get_record(
        store,
        ChecklistSignoff,
        "job_checklist_signoffs",
        _SIGNOFF_COLUMNS,
        signoff_id,
        "checklist sign-off",
    )
