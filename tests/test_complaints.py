"""Complaints workflow: deadlines, transitions, ageing, summary."""

from datetime import date

import pytest

from helpers import ACTOR, make_customer
from truemark.complaints import complaint_ageing, complaint_summary, receive_complaint
from truemark.complaints_workflow import (
    acknowledge_complaint,
    close_complaint,
    investigate_complaint,
    list_complaint_events,
    list_complaints,
    reject_complaint,
    respond_complaint,
)
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store


def receive(store: Store, customer_id: int, code: str = "CMP-1", severity: str = "major"):
    return receive_complaint(
        store,
        actor=ACTOR,
        code=code,
        customer_id=customer_id,
        received_on="2026-12-01",
        channel="email",
        category="turnaround",
        description="Certificates arrived three weeks late",
        severity=severity,
    )


def test_complaint_lifecycle_and_deadline() -> None:
    with Store.open(":memory:") as store:
        customer = make_customer(store)
        complaint = receive(store, customer.id)
        assert complaint.status == "received"
        assert complaint.response_due_on == date(2026, 12, 6)
        acknowledged = acknowledge_complaint(
            store, actor=ACTOR, complaint_id=complaint.id, on="2026-12-02", owner="sam"
        )
        assert acknowledged.owner == "sam"
        investigate_complaint(store, actor=ACTOR, complaint_id=complaint.id, on="2026-12-03")
        responded = respond_complaint(
            store,
            actor=ACTOR,
            complaint_id=complaint.id,
            on="2026-12-05",
            response="Backlog cleared and certificates reissued",
            root_cause="Reviewer absence without cover",
        )
        assert responded.responded_on == date(2026, 12, 5)
        with pytest.raises(BlockedError):
            close_complaint(store, actor=ACTOR, complaint_id=complaint.id, on="2026-12-06")
        closed = close_complaint(
            store,
            actor=ACTOR,
            complaint_id=complaint.id,
            on="2026-12-06",
            corrective_action="Deputy reviewer rota published",
            satisfaction=4,
        )
        assert closed.status == "closed"
        assert closed.satisfaction == 4
        kinds = [event.kind for event in list_complaint_events(store, complaint.id)]
        assert kinds == ["received", "acknowledged", "investigating", "responded", "closed"]
        assert [row.code for row in list_complaints(store, status="closed")] == ["CMP-1"]


def test_complaint_rejection_and_validation() -> None:
    with Store.open(":memory:") as store:
        customer = make_customer(store)
        complaint = receive(store, customer.id, severity="critical")
        assert complaint.response_due_on == date(2026, 12, 3)
        with pytest.raises(ConflictError):
            receive(store, customer.id)
        with pytest.raises(ValidationError):
            receive(store, customer.id, code="CMP-2", severity="urgent")
        rejected = reject_complaint(
            store,
            actor=ACTOR,
            complaint_id=complaint.id,
            on="2026-12-02",
            reason="Certificates were delivered on the promised date",
        )
        assert rejected.status == "rejected"
        with pytest.raises(BlockedError):
            reject_complaint(
                store, actor=ACTOR, complaint_id=complaint.id, on="2026-12-03", reason="again"
            )


def test_complaint_ageing_and_summary() -> None:
    with Store.open(":memory:") as store:
        customer = make_customer(store)
        receive(store, customer.id)
        ageing = complaint_ageing(store, as_of=date(2026, 12, 10))
        assert ageing[0].days_overdue == 4
        assert ageing[0].age_days == 9
        summary = complaint_summary(store, since=date(2026, 12, 1), until=date(2026, 12, 31))
        assert summary["received"] == 1
        assert summary["by_category"] == {"turnaround": 1}
        assert summary["average_response_days"] is None
