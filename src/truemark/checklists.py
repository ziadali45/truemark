"""Procedure execution checklists: ordered steps signed off per job.

A template belongs to a procedure and lists the bench steps that
procedure demands, in order. Applying a procedure to a job starts
its active templates on that job; each step is then signed off
(pass, fail or not-applicable, with actor and day) during execution.
A job cannot complete while a started checklist still has required
steps unsigned or failed — the gate lives in
:func:`require_checklists_complete`, called by the job lifecycle.
Templates are edited by adding steps or deactivating the template;
steps already signed on a job are history and never rewritten.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.procedures import get_procedure
from truemark.records import (
    audit_change,
    count_where,
    create_coded,
    flip_active,
    from_row,
    get_by_code,
    get_record,
    insert_fields,
    list_filtered,
    require_row,
    update_fields,
)
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code, require_text

_TEMPLATE_COLUMNS = "id, code, procedure_id, name, active, created_by, note"
_STEP_COLUMNS = "id, template_id, position, title, instruction, required"
_JOB_COLUMNS = "id, job_id, template_id, status, started_by, started_on, completed_on"
_SIGNOFF_COLUMNS = "id, job_checklist_id, step_id, result, signed_by, signed_on, note"
RESULTS = ("pass", "fail", "na")


class ChecklistTemplate(NamedTuple):
    id: int
    code: str
    procedure_id: int
    name: str
    active: bool
    created_by: str
    note: str


class ChecklistStep(NamedTuple):
    id: int
    template_id: int
    position: int
    title: str
    instruction: str
    required: bool


def create_template(
    store: Store,
    *,
    actor: str,
    code: str,
    procedure_id: int,
    name: str,
    note: str = "",
) -> ChecklistTemplate:
    code = require_code("code", code)
    fields = {
        "procedure_id": procedure_id,
        "name": require_text("name", name),
        "created_by": actor.strip(),
        "note": optional_text("note", note),
    }
    with store.mutation(actor) as actor:
        procedure = get_procedure(store, procedure_id)
        if not procedure.active:
            raise BlockedError(f"procedure {procedure.code} is inactive")
        template_id = create_coded(
            store,
            actor,
            "checklist_templates",
            "checklist template",
            "checklist_template",
            code,
            fields,
        )
    return get_template(store, template_id)


def get_template(store: Store, template_id: int) -> ChecklistTemplate:
    return get_record(
        store,
        ChecklistTemplate,
        "checklist_templates",
        _TEMPLATE_COLUMNS,
        template_id,
        "checklist template",
    )


def get_template_by_code(store: Store, code: str) -> ChecklistTemplate:
    return get_by_code(
        store,
        ChecklistTemplate,
        "checklist_templates",
        _TEMPLATE_COLUMNS,
        code,
        "checklist template",
    )


def list_templates(
    store: Store,
    *,
    procedure_id: int | None = None,
    active_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[ChecklistTemplate]:
    filters = [("procedure_id", procedure_id), ("active", 1 if active_only else None)]
    return list_filtered(
        store,
        ChecklistTemplate,
        "checklist_templates",
        _TEMPLATE_COLUMNS,
        filters,
        "procedure_id, code",
        (limit, offset),
    )


def set_template_active(
    store: Store, *, actor: str, template_id: int, active: bool
) -> ChecklistTemplate:
    with store.mutation(actor) as actor:
        template = get_template(store, template_id)
        flip_active(
            store,
            actor=actor,
            table="checklist_templates",
            entity_type="checklist_template",
            entity_id=template_id,
            code=template.code,
            current=template.active,
            active=active,
            action="checklist_template.activate" if active else "checklist_template.deactivate",
            label="checklist template",
        )
    return get_template(store, template_id)


def add_step(
    store: Store,
    *,
    actor: str,
    template_id: int,
    title: str,
    instruction: str = "",
    required: bool = True,
    position: int | None = None,
) -> ChecklistStep:
    title = require_text("title", title, max_length=120)
    if position is not None and (isinstance(position, bool) or position < 1):
        raise ValidationError(f"position must be a positive integer, got {position!r}")
    with store.mutation(actor) as actor:
        template = get_template(store, template_id)
        if not template.active:
            raise BlockedError(f"checklist template {template.code} is inactive")
        clash = store.query_one(
            "SELECT id FROM checklist_steps WHERE template_id = ? AND title = ?",
            (template_id, title),
        )
        if clash is not None:
            raise ConflictError(f"step already exists on template {template.code}: {title}")
        if position is None:
            position = (
                count_where(
                    store,
                    "SELECT COALESCE(MAX(position), 0) FROM checklist_steps WHERE template_id = ?",
                    (template_id,),
                )
                + 1
            )
        taken = store.query_one(
            "SELECT title FROM checklist_steps WHERE template_id = ? AND position = ?",
            (template_id, position),
        )
        if taken is not None:
            raise ConflictError(
                f"position {position} on template {template.code} is '{taken['title']}'"
            )
        step_id = insert_fields(
            store,
            "checklist_steps",
            {
                "template_id": template_id,
                "position": position,
                "title": title,
                "instruction": optional_text("instruction", instruction),
                "required": 1 if required else 0,
            },
        )
        audit_change(
            store,
            actor,
            "checklist_template.step_add",
            "checklist_template",
            template_id,
            f"{template.code}:{position}:{title}",
        )
    return get_step(store, step_id)


def get_step(store: Store, step_id: int) -> ChecklistStep:
    return get_record(
        store, ChecklistStep, "checklist_steps", _STEP_COLUMNS, step_id, "checklist step"
    )


def list_steps(store: Store, template_id: int) -> list[ChecklistStep]:
    get_template(store, template_id)
    rows = store.query_all(
        f"SELECT {_STEP_COLUMNS} FROM checklist_steps WHERE template_id = ? ORDER BY position",
        (template_id,),
    )
    return [from_row(ChecklistStep, row) for row in rows]


class JobChecklist(NamedTuple):
    id: int
    job_id: int
    template_id: int
    status: str
    started_by: str
    started_on: date
    completed_on: date | None


def get_job_checklist(store: Store, job_checklist_id: int) -> JobChecklist:
    return get_record(
        store, JobChecklist, "job_checklists", _JOB_COLUMNS, job_checklist_id, "job checklist"
    )


def _job_row(store: Store, job_id: int) -> tuple[str, str, int | None]:
    row = require_row(
        store,
        "SELECT code, status, procedure_id FROM calibration_jobs WHERE id = ?",
        (job_id,),
        f"job not found: {job_id}",
    )
    procedure_id = int(row["procedure_id"]) if row["procedure_id"] is not None else None
    return str(row["code"]), str(row["status"]), procedure_id


def start_checklist(
    store: Store, *, actor: str, job_id: int, template_id: int, on: str
) -> JobChecklist:
    """Start one template on a job; the job must follow its procedure."""
    started = parse_date("on", on)
    with store.mutation(actor) as actor:
        job_code, status, procedure_id = _job_row(store, job_id)
        if status in ("completed", "cancelled"):
            raise BlockedError(f"job {job_code} is {status}; cannot start a checklist")
        template = get_template(store, template_id)
        if not template.active:
            raise BlockedError(f"checklist template {template.code} is inactive")
        if procedure_id != template.procedure_id:
            raise BlockedError(
                f"template {template.code} belongs to procedure {template.procedure_id},"
                f" job {job_code} follows procedure {procedure_id}"
            )
        if not list_steps(store, template_id):
            raise BlockedError(f"checklist template {template.code} has no steps")
        existing = store.query_one(
            "SELECT id FROM job_checklists WHERE job_id = ? AND template_id = ?",
            (job_id, template_id),
        )
        if existing is not None:
            raise ConflictError(f"job {job_code} already started template {template.code}")
        checklist_id = insert_fields(
            store,
            "job_checklists",
            {
                "job_id": job_id,
                "template_id": template_id,
                "started_by": actor,
                "started_on": started.isoformat(),
            },
        )
        audit_change(
            store,
            actor,
            "job_checklist.start",
            "job",
            job_id,
            f"{job_code}:{template.code}",
        )
    return get_job_checklist(store, checklist_id)


def start_for_procedure(
    store: Store, *, actor: str, job_id: int, procedure_id: int, on: str
) -> list[JobChecklist]:
    """Start every active, non-empty template of a procedure on a job.

    Called when a procedure is applied to a job, inside that
    mutation, so a job never follows a procedure whose execution
    checklist was silently skipped.
    """
    started = []
    for template in list_templates(store, procedure_id=procedure_id, active_only=True):
        if list_steps(store, template.id):
            started.append(
                start_checklist(store, actor=actor, job_id=job_id, template_id=template.id, on=on)
            )
    return started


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


def _required_outstanding(store: Store, checklist: JobChecklist) -> list[ChecklistStep]:
    """Required steps not yet signed pass/na, in template order."""
    signed = {signoff.step_id: signoff.result for signoff in list_signoffs(store, checklist.id)}
    return [
        step
        for step in list_steps(store, checklist.template_id)
        if step.required and signed.get(step.id) not in ("pass", "na")
    ]


def _refresh_status(store: Store, checklist: JobChecklist, on: date) -> None:
    outstanding = _required_outstanding(store, checklist)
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
        job_code, status, _procedure = _job_row(store, checklist.job_id)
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
            item
            for item in _required_outstanding(store, checklist)
            if item.position < step.position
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
