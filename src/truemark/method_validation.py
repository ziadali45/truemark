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
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.procedures import get_procedure
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_decimal,
    parse_non_negative_decimal,
    require_choice,
    require_code,
    require_text,
)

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


def add_criterion(
    store: Store,
    *,
    actor: str,
    validation_id: int,
    parameter: str,
    criterion_kind: str,
    limit_value: str,
    unit: str | None = None,
) -> ValidationCriterion:
    """Add one acceptance criterion; refused once results exist."""
    require_choice("criterion_kind", criterion_kind, CRITERION_KINDS)
    limit = parse_non_negative_decimal("limit_value", limit_value)
    cleaned_parameter = require_text("parameter", parameter, max_length=80)
    with store.mutation(actor) as actor:
        validation = get_validation(store, validation_id)
        if validation.status not in ("planned", "running"):
            raise BlockedError(f"validation {validation.code} is {validation.status}")
        recorded = records.count_where(
            store,
            "SELECT COUNT(*) FROM validation_results r"
            " JOIN validation_criteria c ON c.id = r.criterion_id"
            " WHERE c.validation_id = ?",
            (validation_id,),
        )
        if recorded:
            raise BlockedError("criteria are frozen once results are recorded")
        clash = store.query_one(
            "SELECT id FROM validation_criteria WHERE validation_id = ?"
            " AND parameter = ? AND criterion_kind = ?",
            (validation_id, cleaned_parameter, criterion_kind),
        )
        if clash is not None:
            raise ConflictError(
                f"criterion already exists for {cleaned_parameter}/{criterion_kind}"
            )
        criterion_id = records.insert_fields(
            store,
            "validation_criteria",
            {
                "validation_id": validation_id,
                "parameter": cleaned_parameter,
                "criterion_kind": criterion_kind,
                "limit_value": decimal_text(limit),
                "unit": optional_text("unit", unit, max_length=32),
            },
        )
        detail = f"{validation.code}:{cleaned_parameter}/{criterion_kind}"
        records.audit_change(
            store, actor, "method_validation.criterion", "method_validation", validation_id, detail
        )
    return _get_criterion(store, criterion_id)


def _get_criterion(store: Store, criterion_id: int) -> ValidationCriterion:
    return records.get_record(
        store,
        ValidationCriterion,
        "validation_criteria",
        _CRITERION_COLUMNS,
        criterion_id,
        "validation criterion",
    )


def list_criteria(store: Store, validation_id: int) -> list[ValidationCriterion]:
    get_validation(store, validation_id)
    return records.list_records(
        store,
        ValidationCriterion,
        f"SELECT {_CRITERION_COLUMNS} FROM validation_criteria"
        " WHERE validation_id = ? ORDER BY parameter, criterion_kind",
        (validation_id,),
    )


def record_result(
    store: Store,
    *,
    actor: str,
    criterion_id: int,
    observed_value: str,
    measured_on: str,
    note: str | None = None,
) -> ValidationResult:
    """Record one observed value against a criterion.

    The first result moves a planned validation to running, so the
    register shows work under way without a separate start step.
    """
    observed = parse_decimal("observed_value", observed_value)
    day = parse_date("measured_on", measured_on)
    with store.mutation(actor) as actor:
        criterion = _get_criterion(store, criterion_id)
        validation = get_validation(store, criterion.validation_id)
        if validation.status not in ("planned", "running"):
            raise BlockedError(f"validation {validation.code} is {validation.status}")
        if day < validation.planned_on:
            raise ValidationError("measured_on must not precede planned_on")
        result_id = records.insert_fields(
            store,
            "validation_results",
            {
                "criterion_id": criterion_id,
                "observed_value": decimal_text(observed),
                "measured_on": day.isoformat(),
                "recorded_by": actor,
                "note": optional_text("note", note),
            },
        )
        if validation.status == "planned":
            records.update_fields(store, "method_validations", validation.id, {"status": "running"})
        detail = f"{validation.code}:{criterion.parameter}={decimal_text(observed)}"
        records.audit_change(
            store, actor, "method_validation.result", "method_validation", validation.id, detail
        )
    return records.get_record(
        store,
        ValidationResult,
        "validation_results",
        _RESULT_COLUMNS,
        result_id,
        "validation result",
    )


def list_results(store: Store, validation_id: int) -> list[ValidationResult]:
    get_validation(store, validation_id)
    return records.list_records(
        store,
        ValidationResult,
        "SELECT r.id, r.criterion_id, r.observed_value, r.measured_on,"
        " r.recorded_by, r.note FROM validation_results r"
        " JOIN validation_criteria c ON c.id = r.criterion_id"
        " WHERE c.validation_id = ? ORDER BY r.measured_on, r.id",
        (validation_id,),
    )


class CriterionVerdict(NamedTuple):
    criterion_id: int
    parameter: str
    criterion_kind: str
    limit_value: Decimal
    unit: str
    observed_value: Decimal | None
    results: int
    verdict: str


def _passes(kind: str, limit: Decimal, observed: Decimal) -> bool:
    if kind == "min_recovery":
        return observed >= limit
    if kind == "max_bias":
        return abs(observed) <= limit
    return observed <= limit


def criterion_verdicts(store: Store, validation_id: int) -> list[CriterionVerdict]:
    """Per-criterion verdict from the latest result recorded.

    A re-measurement supersedes the earlier value for the verdict,
    but the result count keeps the repetition visible.
    """
    results = list_results(store, validation_id)
    verdicts = []
    for criterion in list_criteria(store, validation_id):
        own = [result for result in results if result.criterion_id == criterion.id]
        latest = own[-1].observed_value if own else None
        if latest is None:
            verdict = "no_result"
        elif _passes(criterion.criterion_kind, criterion.limit_value, latest):
            verdict = "pass"
        else:
            verdict = "fail"
        verdicts.append(
            CriterionVerdict(
                criterion_id=criterion.id,
                parameter=criterion.parameter,
                criterion_kind=criterion.criterion_kind,
                limit_value=criterion.limit_value,
                unit=criterion.unit,
                observed_value=latest,
                results=len(own),
                verdict=verdict,
            )
        )
    return verdicts


def validation_verdict(store: Store, validation_id: int) -> dict[str, object]:
    """Overall verdict: pass, fail, or incomplete with counts."""
    validation = get_validation(store, validation_id)
    verdicts = criterion_verdicts(store, validation_id)
    counts = {
        name: sum(1 for row in verdicts if row.verdict == name)
        for name in ("pass", "fail", "no_result")
    }
    if not verdicts or counts["no_result"]:
        overall = "incomplete"
    elif counts["fail"]:
        overall = "fail"
    else:
        overall = "pass"
    return {
        "validation_id": validation_id,
        "code": validation.code,
        "status": validation.status,
        "verdict": overall,
        "criteria": len(verdicts),
        **counts,
    }


def _decide(
    store: Store, actor: str, validation_id: int, on: str, conclusion: str, approve: bool
) -> MethodValidation:
    day = parse_date("on", on)
    validation = get_validation(store, validation_id)
    if validation.status not in ("planned", "running", "completed"):
        raise BlockedError(f"validation {validation.code} is already {validation.status}")
    if day < validation.planned_on:
        raise ValidationError("decision date must not precede planned_on")
    verdict = validation_verdict(store, validation_id)["verdict"]
    if approve and verdict != "pass":
        raise BlockedError(f"cannot approve validation {validation.code}: verdict is {verdict}")
    status = "approved" if approve else "rejected"
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "method_validations",
            validation_id,
            {
                "status": status,
                "conclusion": require_text("conclusion", conclusion, max_length=1000),
                "decided_on": day.isoformat(),
                "decided_by": actor,
            },
        )
        records.audit_change(
            store,
            actor,
            f"method_validation.{status}",
            "method_validation",
            validation_id,
            f"{validation.code}:{verdict}",
        )
    return get_validation(store, validation_id)


def approve_validation(
    store: Store, *, actor: str, validation_id: int, on: str, conclusion: str
) -> MethodValidation:
    """Approve only when every criterion's latest result passes."""
    return _decide(store, actor, validation_id, on, conclusion, approve=True)


def reject_validation(
    store: Store, *, actor: str, validation_id: int, on: str, conclusion: str
) -> MethodValidation:
    """Reject a validation, recording why in the conclusion."""
    return _decide(store, actor, validation_id, on, conclusion, approve=False)


def validation_summary(store: Store, *, as_of: date) -> dict[str, object]:
    """Register totals by status plus overdue open validations."""
    rows = list_validations(store)
    by_status = {status: sum(1 for row in rows if row.status == status) for status in STATUSES}
    overdue = [
        row.code
        for row in rows
        if row.status in ("planned", "running") and row.due_on is not None and row.due_on < as_of
    ]
    return {"as_of": as_of, "total": len(rows), "by_status": by_status, "overdue": overdue}
