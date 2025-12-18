"""Subcontractor audit scheduling: risk-based due dates and refusals."""

from datetime import date

import pytest

from helpers import ACTOR
from truemark.errors import BlockedError
from truemark.store import Store
from truemark.subcontract import create_subcontractor
from truemark.subcontractor_audits import (
    cancel_audit,
    complete_audit,
    get_audit,
    list_audits,
    overdue_audits,
    plan_audit,
    reschedule_audit,
    risk_for_outcome,
    schedule_audit,
)
from truemark.supplier_evaluate import evaluate_supplier


def make_lab(store: Store, code: str = "EXT-A") -> int:
    return create_subcontractor(store, actor=ACTOR, code=code, name=f"Lab {code}").id


def evaluate(store: Store, sub_id: int, score: int, on: str = "2026-06-15") -> None:
    evaluate_supplier(
        store,
        actor=ACTOR,
        code=f"EV-{sub_id}-{score}",
        subcontractor_id=sub_id,
        evaluated_on=on,
        period_start="2026-01-01",
        period_end=on,
        quality_score=score,
        turnaround_score=score,
        communication_score=score,
        price_score=score,
    )


def test_risk_bands_by_outcome() -> None:
    assert risk_for_outcome("approved") == ("low", 24)
    assert risk_for_outcome("conditional") == ("medium", 12)
    assert risk_for_outcome("suspended") == ("high", 6)
    assert risk_for_outcome("rejected") == ("critical", 3)
    assert risk_for_outcome("unrated") == ("medium", 12)


def test_unrated_lab_plans_on_yearly_cycle_from_plan_date(store: Store) -> None:
    audit = plan_audit(
        store, actor=ACTOR, code="AUD-1", subcontractor_id=make_lab(store), planned_on="2027-01-10"
    )
    assert audit.risk_band == "medium"
    assert audit.interval_months == 12
    assert audit.due_on == date(2028, 1, 10)
    assert audit.evaluation_id is None
    assert audit.status == "planned"


def test_due_date_runs_from_evaluation_not_plan_date(store: Store) -> None:
    sub_id = make_lab(store)
    evaluate(store, sub_id, 5)
    audit = plan_audit(
        store, actor=ACTOR, code="AUD-2", subcontractor_id=sub_id, planned_on="2027-01-10"
    )
    assert audit.risk_band == "low"
    assert audit.due_on == date(2028, 6, 15)
    assert audit.evaluation_id is not None


def test_suspended_lab_is_due_soon_and_overdue_at_once(store: Store) -> None:
    sub_id = make_lab(store)
    evaluate(store, sub_id, 2, on="2026-01-15")
    audit = plan_audit(
        store, actor=ACTOR, code="AUD-3", subcontractor_id=sub_id, planned_on="2027-01-10"
    )
    assert audit.risk_band == "high"
    assert audit.due_on == date(2026, 7, 15)
    assert [row.code for row in overdue_audits(store, as_of="2027-01-10")] == ["AUD-3"]
    assert overdue_audits(store, as_of="2026-07-15") == []


def test_second_open_audit_refused_until_first_closes(store: Store) -> None:
    sub_id = make_lab(store)
    audit = plan_audit(
        store, actor=ACTOR, code="AUD-4", subcontractor_id=sub_id, planned_on="2027-01-10"
    )
    with pytest.raises(BlockedError, match="already has open audit AUD-4"):
        plan_audit(
            store, actor=ACTOR, code="AUD-5", subcontractor_id=sub_id, planned_on="2027-02-01"
        )
    cancel_audit(store, actor=ACTOR, audit_id=audit.id, reason="lab merged into sister site")
    replanned = plan_audit(
        store, actor=ACTOR, code="AUD-5", subcontractor_id=sub_id, planned_on="2027-02-01"
    )
    assert replanned.status == "planned"
    assert [row.code for row in list_audits(store, subcontractor_id=sub_id)] == [
        "AUD-4",
        "AUD-5",
    ]


def test_schedule_reschedule_complete_flow(store: Store) -> None:
    audit = plan_audit(
        store, actor=ACTOR, code="AUD-6", subcontractor_id=make_lab(store), planned_on="2027-01-10"
    )
    scheduled = schedule_audit(
        store, actor=ACTOR, audit_id=audit.id, scheduled_on="2027-03-01", auditor="priya"
    )
    assert scheduled.status == "scheduled"
    assert scheduled.auditor == "priya"
    moved = reschedule_audit(
        store, actor=ACTOR, audit_id=audit.id, scheduled_on="2027-04-01", reason="auditor ill"
    )
    assert moved.reschedule_count == 1
    assert moved.last_reason == "auditor ill"
    assert moved.due_on == audit.due_on
    done = complete_audit(
        store,
        actor=ACTOR,
        audit_id=audit.id,
        completed_on="2027-04-01",
        outcome="conditional",
        findings="traceability chain sampled; one expired sticker",
    )
    assert done.status == "completed"
    assert done.outcome == "conditional"
    assert get_audit(store, audit.id).completed_on == date(2027, 4, 1)
