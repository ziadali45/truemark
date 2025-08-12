"""OOT decision, notification, actions and closure gates."""

import pytest

from helpers import ACTOR
from test_oot_cases import oot_job
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.oot_actions import add_action, finish_action, list_actions, overdue_actions
from truemark.oot_cases import open_case
from truemark.oot_closure import close_case
from truemark.oot_impact import assess_case
from truemark.oot_workflow import decide_case, record_notification
from truemark.store import Store


def opened_case(store: Store, code: str = "OOT-WF", assess: bool = True) -> int:
    job_id = oot_job(store, code=f"JOB-{code}")
    case = open_case(store, actor=ACTOR, code=code, job_id=job_id, opened_on="2026-12-05")
    if assess:
        assess_case(store, actor="bob", case_id=case.id, assessed_on="2026-12-06")
    return case.id


def test_decision_requires_assessment_then_records(store: Store) -> None:
    case_id = opened_case(store, assess=False)
    with pytest.raises(InvalidTransitionError, match="no impact assessment"):
        decide_case(
            store,
            actor="bob",
            case_id=case_id,
            decision="no_impact",
            decided_on="2026-12-07",
            note="within drift allowance",
        )
    assess_case(store, actor="bob", case_id=case_id, assessed_on="2026-12-06")
    decided = decide_case(
        store,
        actor="bob",
        case_id=case_id,
        decision="no_impact",
        decided_on="2026-12-07",
        note="drift after last use",
    )
    assert (decided.decision, decided.decided_by) == ("no_impact", "bob")
    with pytest.raises(ConflictError, match="already decided"):
        decide_case(
            store,
            actor="bob",
            case_id=case_id,
            decision="notify_customer",
            decided_on="2026-12-08",
            note="changed mind",
        )
    with pytest.raises(InvalidTransitionError, match="does not require"):
        record_notification(
            store, actor=ACTOR, case_id=case_id, channel="email", notified_on="2026-12-08"
        )
    closed = close_case(
        store, actor=ACTOR, case_id=case_id, closed_on="2026-12-09", note="no customer impact"
    )
    assert closed.status == "closed"
    with pytest.raises(InvalidTransitionError, match="is closed"):
        assess_case(store, actor="bob", case_id=case_id, assessed_on="2026-12-10")


def test_notify_and_close_gates(store: Store) -> None:
    case_id = opened_case(store, code="OOT-NOTIFY")
    with pytest.raises(InvalidTransitionError, match="no risk decision"):
        close_case(store, actor=ACTOR, case_id=case_id, closed_on="2026-12-09", note="early")
    decide_case(
        store,
        actor="bob",
        case_id=case_id,
        decision="recall_certificates",
        decided_on="2026-12-07",
        note="two certificates suspect",
    )
    with pytest.raises(InvalidTransitionError, match="requires customer notification"):
        close_case(store, actor=ACTOR, case_id=case_id, closed_on="2026-12-09", note="early")
    with pytest.raises(ValidationError, match="before decided_on"):
        record_notification(
            store, actor=ACTOR, case_id=case_id, channel="email", notified_on="2026-12-06"
        )
    notified = record_notification(
        store, actor=ACTOR, case_id=case_id, channel="email", notified_on="2026-12-08"
    )
    assert notified.notify_channel == "email"
    with pytest.raises(ConflictError, match="already notified"):
        record_notification(
            store, actor=ACTOR, case_id=case_id, channel="phone", notified_on="2026-12-09"
        )


def test_actions_block_closure_and_overdue(store: Store) -> None:
    case_id = opened_case(store, code="OOT-ACT")
    decide_case(
        store,
        actor="bob",
        case_id=case_id,
        decision="repeat_calibration",
        decided_on="2026-12-07",
        note="recalibrate before release",
    )
    record_notification(
        store, actor=ACTOR, case_id=case_id, channel="portal", notified_on="2026-12-08"
    )
    action = add_action(
        store,
        actor=ACTOR,
        case_id=case_id,
        title="Book repeat slot",
        owner="sam",
        due_on="2026-12-12",
        created_on="2026-12-08",
    )
    spare = add_action(
        store,
        actor=ACTOR,
        case_id=case_id,
        title="Order seals",
        owner="lee",
        due_on="2026-12-20",
        created_on="2026-12-08",
    )
    with pytest.raises(InvalidTransitionError, match="2 open action"):
        close_case(store, actor=ACTOR, case_id=case_id, closed_on="2026-12-09", note="early")
    overdue = overdue_actions(store, as_of="2026-12-15")
    assert [(row.case_code, row.owner, row.days_overdue) for row in overdue] == [
        ("OOT-ACT", "sam", 3)
    ]
    finish_action(
        store, actor="sam", action_id=action.id, outcome="done", on="2026-12-15", note="booked"
    )
    finish_action(store, actor="lee", action_id=spare.id, outcome="cancelled", on="2026-12-15")
    assert [row.status for row in list_actions(store, case_id)] == ["done", "cancelled"]
    with pytest.raises(InvalidTransitionError, match="not open"):
        finish_action(store, actor="sam", action_id=action.id, outcome="done", on="2026-12-16")
    closed = close_case(
        store,
        actor=ACTOR,
        case_id=case_id,
        closed_on="2026-12-16",
        note="repeat booked, customer told",
    )
    assert closed.closed_by == ACTOR
