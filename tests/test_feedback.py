"""Customer feedback recording, follow-up gates and summary."""

import pytest

from helpers import ACTOR
from truemark.errors import BlockedError, ValidationError
from truemark.feedback import (
    feedback_summary,
    list_feedback,
    record_feedback,
    set_feedback_status,
)
from truemark.specs import Customer
from truemark.store import Store


def test_feedback_flow_and_summary(store: Store, customer: Customer) -> None:
    good = record_feedback(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        received_on="2026-12-10",
        channel="survey",
        score=5,
        comment="Fast turnaround",
    )
    complaint = record_feedback(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        received_on="2026-12-12",
        channel="complaint",
        score=1,
        comment="Certificate late",
    )
    assert [item.id for item in list_feedback(store, status="open")] == [complaint.id, good.id]
    with pytest.raises(BlockedError, match="follow-up note"):
        set_feedback_status(store, actor=ACTOR, feedback_id=complaint.id, status="closed")
    closed = set_feedback_status(
        store,
        actor=ACTOR,
        feedback_id=complaint.id,
        status="closed",
        follow_up="Apologised and expedited reissue",
    )
    assert closed.status == "closed"
    summary = feedback_summary(store, since="2026-12-01", until="2026-12-31")
    assert summary["total"] == 2
    assert summary["average_score"] == "3"
    assert summary["low_scores"] == 1
    assert summary["complaints"] == 1
    assert summary["open"] == 1
    with pytest.raises(ValidationError, match="channel must be one of"):
        record_feedback(
            store, actor=ACTOR, customer_id=customer.id, received_on="2026-12-13", channel="fax"
        )
    with pytest.raises(ValidationError, match="score must be"):
        record_feedback(
            store,
            actor=ACTOR,
            customer_id=customer.id,
            received_on="2026-12-13",
            channel="survey",
            score=9,
        )
