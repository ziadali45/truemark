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
)
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text

_TEMPLATE_COLUMNS = "id, code, procedure_id, name, active, created_by, note"
_STEP_COLUMNS = "id, template_id, position, title, instruction, required"
_JOB_COLUMNS = "id, job_id, template_id, status, started_by, started_on, completed_on"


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


def job_row(store: Store, job_id: int) -> tuple[str, str, int | None]:
    """Job code, status and procedure id, without importing jobs."""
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
        job_code, status, procedure_id = job_row(store, job_id)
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
