"""Complaint analytics: pace, owners, repeats, channels, scores."""

import pytest

from helpers import ACTOR, make_customer
from truemark.complaints import receive_complaint
from truemark.complaints_analytics import (
    breach_queue,
    category_pace,
    channel_mix,
    owner_load,
    repeat_customers,
    response_pace,
    satisfaction_profile,
)
from truemark.complaints_workflow import (
    acknowledge_complaint,
    close_complaint,
    investigate_complaint,
    respond_complaint,
)
from truemark.errors import ValidationError
from truemark.store import Store


def receive(
    store: Store,
    customer_id: int,
    code: str,
    *,
    severity: str = "major",
    channel: str = "email",
    category: str = "turnaround",
    received_on: str = "2026-12-01",
    owner: str | None = None,
) -> int:
    complaint = receive_complaint(
        store,
        actor=ACTOR,
        code=code,
        customer_id=customer_id,
        received_on=received_on,
        channel=channel,
        category=category,
        description="Certificates arrived three weeks late",
        severity=severity,
        owner=owner,
    )
    return complaint.id


def answer(store: Store, complaint_id: int, *, ack: str, respond: str) -> None:
    acknowledge_complaint(store, actor=ACTOR, complaint_id=complaint_id, on=ack)
    investigate_complaint(store, actor=ACTOR, complaint_id=complaint_id, on=ack)
    respond_complaint(
        store,
        actor=ACTOR,
        complaint_id=complaint_id,
        on=respond,
        response="Backlog cleared and certificates reissued",
        root_cause="Reviewer absence without cover",
        corrective_action="Deputy reviewer named",
    )


def test_response_pace_judges_each_severity_against_its_deadline(store: Store) -> None:
    customer = make_customer(store)
    fast = receive(store, customer.id, "CMP-FAST", severity="critical")
    answer(store, fast, ack="2026-12-02", respond="2026-12-03")
    slow = receive(store, customer.id, "CMP-SLOW", severity="critical")
    answer(store, slow, ack="2026-12-06", respond="2026-12-09")
    rows = {row.severity: row for row in response_pace(store)}
    assert rows["critical"].complaints == 2
    assert rows["critical"].on_time_pct == 50.0
    assert rows["critical"].median_ack_days == 3.0
    assert rows["minor"].verdict == "no complaints at this severity"
    assert rows["major"].responded == 0


def test_owner_load_names_unassigned_and_overdue(store: Store) -> None:
    customer = make_customer(store)
    receive(store, customer.id, "CMP-OPEN", severity="critical")
    owned = receive(store, customer.id, "CMP-OWNED", owner="sam")
    answer(store, owned, ack="2026-12-02", respond="2026-12-04")
    close_complaint(store, actor=ACTOR, complaint_id=owned, on="2026-12-05", satisfaction=5)
    rows = owner_load(store, as_of="2026-12-20")
    assert rows[0].owner == "(unassigned)"
    assert rows[0].risk == "nobody owns these"
    assert rows[0].overdue_responses == 1
    assert rows[0].critical_open == 1
    sam = next(row for row in rows if row.owner == "sam")
    assert sam.closed == 1
    assert sam.median_close_days == 4.0
    assert sam.risk == "steady"


def test_repeat_customers_and_channel_mix(store: Store) -> None:
    customer = make_customer(store)
    receive(store, customer.id, "CMP-A", channel="audit", severity="critical")
    receive(store, customer.id, "CMP-B", category="billing")
    rows = repeat_customers(store)
    assert len(rows) == 1
    assert rows[0].complaints == 2
    assert rows[0].verdict == "repeat with critical history"
    assert "billing" in rows[0].categories
    with pytest.raises(ValidationError):
        repeat_customers(store, minimum=1)
    mix = {row.channel: row for row in channel_mix(store)}
    assert mix["audit"].verdict == "assessor-visible, handle first"
    assert mix["email"].share_pct == 50.0


def test_satisfaction_profile_counts_unscored_closures(store: Store) -> None:
    customer = make_customer(store)
    scored = receive(store, customer.id, "CMP-SCORED")
    answer(store, scored, ack="2026-12-02", respond="2026-12-04")
    close_complaint(store, actor=ACTOR, complaint_id=scored, on="2026-12-05", satisfaction=2)
    profile = satisfaction_profile(store)
    assert profile[0].category == "turnaround"
    assert profile[0].mean_satisfaction == 2.0
    assert profile[0].low_scores == 1
    assert profile[0].verdict == "answered, not resolved"


def test_breach_queue_and_category_pace(store: Store) -> None:
    customer = make_customer(store)
    receive(store, customer.id, "CMP-DUE", severity="critical")
    receive(
        store,
        customer.id,
        "CMP-LATER",
        severity="minor",
        category="billing",
        received_on="2026-12-01",
    )
    queue = breach_queue(store, as_of="2026-12-02", within_days=3)
    assert [row.code for row in queue] == ["CMP-DUE"]
    assert queue[0].days_left == 1
    assert queue[0].action == "acknowledge today"
    with pytest.raises(ValidationError):
        breach_queue(store, as_of="2026-12-02", within_days=99)
    pace = {row.category: row for row in category_pace(store)}
    assert pace["turnaround"].critical == 1
    assert pace["turnaround"].verdict == "small category, severe cases"
    assert pace["billing"].open_complaints == 1


def test_pace_and_owner_verdict_branches(store: Store) -> None:
    customer = make_customer(store)
    for index in range(3):
        late = receive(store, customer.id, f"CMP-LATE-{index}", severity="critical")
        answer(store, late, ack="2026-12-02", respond="2026-12-10")
    pace = {row.severity: row for row in response_pace(store)}
    assert pace["critical"].verdict == "deadline routinely missed"
    owned = receive(store, customer.id, "CMP-CRIT", severity="critical", owner="lee")
    assert owned
    load = {row.owner: row for row in owner_load(store, as_of="2026-12-20")}
    assert load["lee"].risk == "critical and overdue"
    for index in range(5):
        receive(
            store,
            customer.id,
            f"CMP-QUEUE-{index}",
            owner="kim",
            received_on="2026-12-18",
        )
    load = {row.owner: row for row in owner_load(store, as_of="2026-12-20")}
    assert load["kim"].risk == "queue concentrated"


def test_repeat_channel_satisfaction_branches(store: Store) -> None:
    customer = make_customer(store)
    other = make_customer(store, code="BETA")
    for index in range(4):
        receive(store, customer.id, f"CMP-R{index}", category="billing")
    receive(store, other.id, "CMP-X1", channel="phone")
    receive(store, other.id, "CMP-X2", channel="phone", category="billing")
    repeats = {row.customer_id: row for row in repeat_customers(store)}
    assert repeats[customer.id].verdict == "same failure repeatedly"
    assert repeats[other.id].verdict == "repeat customer"
    mix = {row.channel: row for row in channel_mix(store)}
    assert mix["email"].verdict == "dominant channel"
    profile = {row.category: row for row in satisfaction_profile(store)}
    assert profile["billing"].verdict == "nothing closed yet"


def test_breach_and_category_branches(store: Store) -> None:
    customer = make_customer(store)
    overdue = receive(store, customer.id, "CMP-OVER", severity="critical")
    acknowledge_complaint(store, actor=ACTOR, complaint_id=overdue, on="2026-12-02")
    due_today = receive(store, customer.id, "CMP-TODAY", severity="major", received_on="2026-12-01")
    acknowledge_complaint(store, actor=ACTOR, complaint_id=due_today, on="2026-12-02")
    soon = receive(
        store,
        customer.id,
        "CMP-SOON",
        severity="minor",
        category="billing",
        received_on="2026-12-04",
    )
    acknowledge_complaint(store, actor=ACTOR, complaint_id=soon, on="2026-12-05")
    queue = {row.code: row for row in breach_queue(store, as_of="2026-12-06", within_days=10)}
    assert queue["CMP-OVER"].action == "respond and apologise for delay"
    assert queue["CMP-TODAY"].action == "respond today"
    assert queue["CMP-SOON"].action == "draft the response now"
    pace = {row.category: row for row in category_pace(store)}
    assert pace["billing"].verdict == "nothing closed yet"


def test_slow_ack_audit_channel_and_unasked_closure(store: Store) -> None:
    customer = make_customer(store)
    slow = receive(store, customer.id, "CMP-SLOWACK", channel="audit")
    answer(store, slow, ack="2026-12-06", respond="2026-12-07")
    mix = {row.channel: row for row in channel_mix(store)}
    assert mix["audit"].verdict == "assessor-visible, handle first"
    closed = receive(store, customer.id, "CMP-UNASKED", category="billing")
    answer(store, closed, ack="2026-12-02", respond="2026-12-03")
    close_complaint(store, actor=ACTOR, complaint_id=closed, on="2026-12-04")
    pace = {row.severity: row for row in response_pace(store)}
    assert pace["major"].verdict == "acknowledgement too slow"
    profile = {row.category: row for row in satisfaction_profile(store)}
    assert profile["billing"].verdict == "closed without asking"
    category = {row.category: row for row in category_pace(store)}
    assert category["billing"].verdict == "ordinary pace"


def test_promise_kept_and_unhappy_closures(store: Store) -> None:
    customer = make_customer(store)
    for index, score in enumerate((5, 1)):
        complaint = receive(store, customer.id, f"CMP-P{index}", category="result")
        answer(store, complaint, ack="2026-12-02", respond="2026-12-03")
        close_complaint(
            store,
            actor=ACTOR,
            complaint_id=complaint,
            on="2026-12-04",
            satisfaction=score,
        )
    pace = {row.severity: row for row in response_pace(store)}
    assert pace["major"].verdict == "promise kept"
    profile = {row.category: row for row in satisfaction_profile(store)}
    assert profile["result"].verdict == "some customers left unhappy"
    unacked = receive(store, customer.id, "CMP-UNACK", severity="critical")
    assert unacked
    queue = breach_queue(store, as_of="2026-12-02")
    assert queue[0].action == "acknowledge today"


def test_watch_tail_and_overdue_owner(store: Store) -> None:
    customer = make_customer(store)
    fast = receive(store, customer.id, "CMP-W1")
    answer(store, fast, ack="2026-12-02", respond="2026-12-03")
    slow = receive(store, customer.id, "CMP-W2")
    answer(store, slow, ack="2026-12-02", respond="2026-12-09")
    pace = {row.severity: row for row in response_pace(store)}
    assert pace["major"].verdict == "watch the tail"
    receive(store, customer.id, "CMP-W3", owner="sam")
    load = {row.owner: row for row in owner_load(store, as_of="2026-12-20")}
    assert load["sam"].risk == "responses overdue"
    repeats = repeat_customers(store)
    assert repeats[0].verdict == "same failure repeatedly"


def test_relationship_risk_and_unresolved_closures(store: Store) -> None:
    customer = make_customer(store)
    categories = ("result", "billing", "certificate", "communication")
    for index, category in enumerate(categories):
        complaint = receive(store, customer.id, f"CMP-R{index}", category=category)
        answer(store, complaint, ack="2026-12-02", respond="2026-12-09")
        close_complaint(
            store,
            actor=ACTOR,
            complaint_id=complaint,
            on="2027-02-01",
            satisfaction=2,
        )
    repeats = repeat_customers(store)
    assert repeats[0].verdict == "relationship at risk"
    profile = {row.category: row for row in satisfaction_profile(store)}
    assert profile["result"].verdict == "answered, not resolved"
    pace = {row.category: row for row in category_pace(store)}
    assert pace["result"].verdict == "closes slowly"
    mix = {row.channel: row for row in channel_mix(store)}
    assert mix["email"].verdict == "slowest answers arrive here"
