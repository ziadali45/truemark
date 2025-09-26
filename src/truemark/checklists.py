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

from typing import NamedTuple

from truemark.errors import BlockedError
from truemark.procedures import get_procedure
from truemark.records import create_coded, flip_active, get_by_code, get_record, list_filtered
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text

_TEMPLATE_COLUMNS = "id, code, procedure_id, name, active, created_by, note"
_STEP_COLUMNS = "id, template_id, position, title, instruction, required"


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
