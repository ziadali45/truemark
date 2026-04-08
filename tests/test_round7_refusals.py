"""Refusal branches in dunning, audit planning and CAPA/audit flow."""

import pytest

from helpers import ACTOR, complete_job, make_job, make_point
from test_credit import draft_invoice
from truemark.audit_findings import raise_finding
from truemark.audit_planning import coverage_report, create_entry
from truemark.audits import cancel_audit, complete_audit, create_audit, start_audit
from truemark.branches import create_branch
from truemark.capa_actions import complete_action, create_action
from truemark.capa_verify import cancel_action, verify_action
from truemark.dunning import record_reminder
from truemark.dunning_promises import escalation_paused, record_promise, resolve_promise
from truemark.dunning_report import effectiveness, invoice_schedule
from truemark.errors import BlockedError, InvalidTransitionError, NotFoundError, ValidationError
from truemark.intervals import interval_advice
from truemark.measurements import record_reading
from truemark.store import Store


def test_dunning_refusals(store: Store) -> None:
    _customer_id, invoice_id = draft_invoice(store, "INV-R1")
    with pytest.raises(ValidationError, match="level must be 1 to 4"):
        record_reminder(store, actor=ACTOR, invoice_id=invoice_id, level=5, sent_on="2026-12-01")
    with pytest.raises(BlockedError, match="not open for reminders"):
        record_reminder(store, actor=ACTOR, invoice_id=invoice_id, level=1, sent_on="2026-12-01")
    with pytest.raises(BlockedError, match="not open for promises"):
        record_promise(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            promised_on="2026-12-20",
            amount_cents=100,
            recorded_on="2026-12-10",
        )
    with pytest.raises(ValidationError, match="must not precede recorded_on"):
        record_promise(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            promised_on="2026-12-01",
            amount_cents=100,
            recorded_on="2026-12-10",
        )
    assert not escalation_paused(store, invoice_id, as_of="2026-12-10")
    with pytest.raises(ValidationError, match="no due or issue date"):
        invoice_schedule(store, invoice_id)
    with pytest.raises(ValidationError, match="window_days"):
        effectiveness(store, window_days=-1)
    with pytest.raises(NotFoundError, match="does not exist"):
        resolve_promise(
            store, actor=ACTOR, promise_id=999, outcome="kept", resolved_on="2026-12-10"
        )


def test_audit_planning_refusals_and_branch_coverage(store: Store) -> None:
    base = {"actor": ACTOR, "year": 2027, "area": "Mass", "owner": "qm"}
    with pytest.raises(ValidationError, match="inside the programme year"):
        create_entry(store, risk="low", first_planned_on="2026-01-01", **base)
    with pytest.raises(ValidationError, match="divide the year"):
        create_entry(store, risk="low", first_planned_on="2027-01-01", frequency_months=5, **base)
    branch = create_branch(store, actor=ACTOR, code="EAST", name="East lab")
    create_entry(
        store,
        risk="medium",
        first_planned_on="2027-02-01",
        branch_id=branch.id,
        clause="6.4",
        **base,
    )
    rows = coverage_report(store, year=2027, as_of="2027-12-31")
    assert [(row.area, row.completed, row.uncovered) for row in rows] == [("Mass", 0, True)]


def test_audit_and_capa_refusals(store: Store) -> None:
    audit = create_audit(
        store,
        actor=ACTOR,
        code="IA-R1",
        title="Refusals",
        scope="QMS",
        lead_auditor="qm",
        planned_on="2026-03-01",
    )
    start_audit(store, actor=ACTOR, audit_id=audit.id, started_on="2026-03-02")
    raise_finding(
        store,
        actor=ACTOR,
        audit_id=audit.id,
        code="F-R1",
        severity="major",
        description="Gap",
        raised_on="2026-03-03",
    )
    with pytest.raises(ValidationError, match="before started_on"):
        complete_audit(
            store, actor=ACTOR, audit_id=audit.id, completed_on="2026-03-01", conclusion="x"
        )
    with pytest.raises(BlockedError, match="open major"):
        complete_audit(
            store, actor=ACTOR, audit_id=audit.id, completed_on="2026-03-04", conclusion="x"
        )
    cancelled = cancel_audit(store, actor=ACTOR, audit_id=audit.id, reason="superseded")
    assert cancelled.status == "cancelled"
    with pytest.raises(InvalidTransitionError, match="already cancelled"):
        cancel_audit(store, actor=ACTOR, audit_id=audit.id)
    action = create_action(
        store,
        actor=ACTOR,
        code="CAPA-R1",
        kind="corrective",
        description="Fix it",
        owner="owner1",
        due_on="2026-04-01",
    )
    complete_action(store, actor="owner1", action_id=action.id, completed_on="2026-03-20")
    with pytest.raises(BlockedError, match="other than the owner"):
        verify_action(store, actor="owner1", action_id=action.id, verified_on="2026-03-21")
    with pytest.raises(ValidationError, match="before completed_on"):
        verify_action(store, actor=ACTOR, action_id=action.id, verified_on="2026-03-19")
    other = create_action(
        store,
        actor=ACTOR,
        code="CAPA-R2",
        kind="preventive",
        description="Prevent it",
        owner="owner1",
        due_on="2026-04-01",
    )
    assert cancel_action(store, actor=ACTOR, action_id=other.id).status == "cancelled"


def _job_with_as_found(store: Store, code: str, as_found: str) -> int:
    job = make_job(store, code=code)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value=as_found)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.0")
    complete_job(store, job.id)
    return job.instrument_id


def test_interval_advice_branches(store: Store) -> None:
    near = _job_with_as_found(store, "JOB-NEAR", "10.45")
    advice = interval_advice(store, near)
    assert advice.action == "shorten" and "within 20%" in advice.rationale
    mid = _job_with_as_found(store, "JOB-MID", "10.25")
    advice = interval_advice(store, mid)
    assert advice.action == "keep" and "proportionate" in advice.rationale
