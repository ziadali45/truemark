"""Laboratory method validation records.

A validation plan states acceptance criteria before any result
exists; results are then recorded against those criteria and the
verdict is computed from the evidence, never typed in. Approval
is refused while any criterion lacks a result or fails, so an
approved validation always means every pre-stated criterion was
met. Criteria are frozen once results start arriving: moving a
limit after seeing the data would make the verdict meaningless.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.procedures import get_procedure
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_text

CRITERION_KINDS = ("max_bias", "max_rsd", "min_recovery", "max_uncertainty")
STATUSES = ("planned", "running", "completed", "approved", "rejected")
_COLUMNS = (
    "id, code, title, method_ref, procedure_id, status, owner, planned_on,"
    " due_on, conclusion, decided_on, decided_by"
)
_CRITERION_COLUMNS = "id, validation_id, parameter, criterion_kind, limit_value, unit"
_RESULT_COLUMNS = "id, criterion_id, observed_value, measured_on, recorded_by, note"


class MethodValidation(NamedTuple):
    id: int
    code: str
    title: str
    method_ref: str
    procedure_id: int | None
    status: str
    owner: str
    planned_on: date
    due_on: date | None
    conclusion: str
    decided_on: date | None
    decided_by: str


class ValidationCriterion(NamedTuple):
    id: int
    validation_id: int
    parameter: str
    criterion_kind: str
    limit_value: Decimal
    unit: str


class ValidationResult(NamedTuple):
    id: int
    criterion_id: int
    observed_value: Decimal
    measured_on: date
    recorded_by: str
    note: str


def get_validation(store: Store, validation_id: int) -> MethodValidation:
    return records.get_record(
        store, MethodValidation, "method_validations", _COLUMNS, validation_id, "method validation"
    )


def create_validation(
    store: Store,
    *,
    actor: str,
    code: str,
    title: str,
    method_ref: str,
    planned_on: str,
    procedure_id: int | None = None,
    owner: str | None = None,
    due_on: str | None = None,
) -> MethodValidation:
    cleaned = require_code("code", code)
    planned = parse_date("planned_on", planned_on)
    due = parse_date("due_on", due_on) if due_on else None
    if due is not None and due < planned:
        raise ValidationError("due_on must not precede planned_on")
    with store.mutation(actor) as actor:
        if procedure_id is not None:
            get_procedure(store, procedure_id)
        validation_id = records.create_coded(
            store,
            actor,
            "method_validations",
            "method validation",
            "method_validation",
            cleaned,
            {
                "title": require_text("title", title, max_length=200),
                "method_ref": require_text("method_ref", method_ref, max_length=120),
                "procedure_id": procedure_id,
                "owner": optional_text("owner", owner, max_length=100),
                "planned_on": planned.isoformat(),
                "due_on": due.isoformat() if due else None,
            },
        )
    return get_validation(store, validation_id)


def list_validations(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[MethodValidation]:
    records.validate_status("method validation", status, STATUSES)
    return records.list_filtered(
        store,
        MethodValidation,
        "method_validations",
        _COLUMNS,
        [("status", status)],
        "planned_on, code",
        (limit, offset),
    )
