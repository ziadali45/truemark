"""Method validation: criteria, results, verdict, approval gate."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.method_validation import (
    MethodValidation,
    add_criterion,
    approve_validation,
    create_validation,
    criterion_verdicts,
    list_criteria,
    list_results,
    list_validations,
    record_result,
    reject_validation,
    validation_summary,
    validation_verdict,
)
from truemark.procedures import create_procedure
from truemark.store import Store


def _plan(store: Store, code: str = "VAL-1", **extra: object) -> int:
    fields = {
        "actor": ACTOR,
        "code": code,
        "title": "Torque method",
        "method_ref": "SOP-TQ-04",
        "planned_on": "2026-12-01",
        "owner": "sam",
        "due_on": "2026-12-20",
        **extra,
    }
    return create_validation(store, **fields).id  # type: ignore[arg-type]


def _criterion(store: Store, validation_id: int, kind: str, limit: str, parameter: str) -> int:
    return add_criterion(
        store,
        actor=ACTOR,
        validation_id=validation_id,
        parameter=parameter,
        criterion_kind=kind,
        limit_value=limit,
        unit="%",
    ).id


def _result(store: Store, criterion_id: int, value: str, on: str = "2026-12-05") -> None:
    record_result(
        store, actor=ACTOR, criterion_id=criterion_id, observed_value=value, measured_on=on
    )


def _decide(store: Store, validation_id: int, approve: bool = True) -> MethodValidation:
    decide = approve_validation if approve else reject_validation
    return decide(
        store,
        actor=ACTOR,
        validation_id=validation_id,
        on="2026-12-07",
        conclusion="Evidence reviewed",
    )


def test_validation_passes_and_approves(store: Store) -> None:
    procedure = create_procedure(
        store,
        actor=ACTOR,
        code="PROC-TQ",
        name="Torque",
        instrument_type="torque",
        required_competency=3,
    )
    validation_id = _plan(store, "VAL-P", procedure_id=procedure.id)
    bias = _criterion(store, validation_id, "max_bias", "0.5", "bias")
    recovery = _criterion(store, validation_id, "min_recovery", "98", "recovery")
    assert validation_verdict(store, validation_id)["verdict"] == "incomplete"
    with pytest.raises(BlockedError):
        _decide(store, validation_id)
    _result(store, bias, "-0.4")
    _result(store, recovery, "99.1")
    verdict = validation_verdict(store, validation_id)
    assert (verdict["verdict"], verdict["pass"], verdict["status"]) == ("pass", 2, "running")
    approved = _decide(store, validation_id)
    assert approved.status == "approved" and approved.decided_by == ACTOR
    with pytest.raises(BlockedError):
        _decide(store, validation_id, approve=False)
    with pytest.raises(BlockedError):
        _result(store, bias, "0.1")


def test_failing_criterion_blocks_approval(store: Store) -> None:
    validation_id = _plan(store)
    rsd = _criterion(store, validation_id, "max_rsd", "2", "repeatability")
    _result(store, rsd, "3.5")
    rows = criterion_verdicts(store, validation_id)
    assert rows[0].verdict == "fail" and rows[0].observed_value == Decimal("3.5")
    assert validation_verdict(store, validation_id)["verdict"] == "fail"
    with pytest.raises(BlockedError):
        _decide(store, validation_id)
    _result(store, rsd, "1.2")
    rows = criterion_verdicts(store, validation_id)
    assert rows[0].verdict == "pass" and rows[0].results == 2
    rejected = _decide(store, validation_id, approve=False)
    assert rejected.status == "rejected"


def test_validation_refusals(store: Store) -> None:
    validation_id = _plan(store)
    with pytest.raises(ConflictError):
        _plan(store)
    with pytest.raises(ValidationError):
        _plan(store, "VAL-2", planned_on="2026-12-10", due_on="2026-12-01")
    with pytest.raises(NotFoundError):
        _plan(store, "VAL-3", procedure_id=999)
    with pytest.raises(ValidationError):
        _criterion(store, validation_id, "max_error", "1", "error")
    with pytest.raises(ValidationError):
        _criterion(store, validation_id, "max_bias", "-1", "bias")
    bias = _criterion(store, validation_id, "max_bias", "0.5", "bias")
    with pytest.raises(ConflictError):
        _criterion(store, validation_id, "max_bias", "0.6", "bias")
    with pytest.raises(ValidationError):
        _result(store, bias, "0.1", on="2026-11-01")
    _result(store, bias, "0.1")
    with pytest.raises(BlockedError):
        _criterion(store, validation_id, "max_uncertainty", "1", "uncertainty")
    assert len(list_criteria(store, validation_id)) == 1
    assert len(list_results(store, validation_id)) == 1
    with pytest.raises(ValidationError):
        list_validations(store, status="done")
    _decide(store, validation_id, approve=False)
    with pytest.raises(BlockedError):
        _criterion(store, validation_id, "max_rsd", "2", "repeatability")
    other = _plan(store, "VAL-4")
    with pytest.raises(ValidationError):
        approve_validation(
            store, actor=ACTOR, validation_id=other, on="2026-11-01", conclusion="Early"
        )


def test_validation_summary_and_overdue(store: Store) -> None:
    _plan(store, "VAL-A")
    done = _plan(store, "VAL-B")
    _result(store, _criterion(store, done, "max_bias", "1", "bias"), "0.2")
    _decide(store, done)
    summary = validation_summary(store, as_of=date(2026, 12, 25))
    assert summary["total"] == 2 and summary["by_status"]["approved"] == 1
    assert summary["overdue"] == ["VAL-A"]
    assert [row.code for row in list_validations(store, status="planned")] == ["VAL-A"]
