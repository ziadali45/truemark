"""Customer onboarding: ordered steps, finishing, register reports."""

import pytest

from helpers import ACTOR, make_customer
from truemark import onboarding
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.specs import Customer
from truemark.store import Store

REQUIRED = ("intake-details", "credit-check", "contract-signed", "instrument-register")


def _start(store: Store, customer: Customer, code: str = "ONB-1") -> onboarding.Onboarding:
    return onboarding.start_onboarding(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        code=code,
        owner="sam",
        started_on="2027-01-05",
        target_on="2027-02-01",
    )


def _complete(store: Store, onboarding_id: int, key: str) -> onboarding.OnboardingStep:
    return onboarding.complete_step(
        store,
        actor=ACTOR,
        onboarding_id=onboarding_id,
        step_key=key,
        done_on="2027-01-20",
        note=f"evidence for {key}",
    )


def _finish(store: Store, onboarding_id: int, note: str) -> onboarding.Onboarding:
    return onboarding.finish_onboarding(
        store,
        actor=ACTOR,
        onboarding_id=onboarding_id,
        finished_on="2027-01-28",
        note=note,
    )


def test_start_seeds_ordered_steps(store: Store, customer: Customer) -> None:
    track = _start(store, customer)
    steps = onboarding.list_steps(store, track.id)
    assert [step.step_key for step in steps if step.required] == list(REQUIRED)
    assert [step.position for step in steps] == [1, 2, 3, 4, 5, 6]
    progress = onboarding.onboarding_progress(store, track.id)
    assert progress.next_step == "intake-details" and progress.score_pct == 0
    with pytest.raises(ConflictError, match="already onboarding"):
        _start(store, customer, code="ONB-2")
    other = make_customer(store, code="OTHER")
    with pytest.raises(ValidationError, match=r"target_on .* precedes"):
        onboarding.start_onboarding(
            store,
            actor=ACTOR,
            customer_id=other.id,
            code="ONB-BAD",
            owner="sam",
            started_on="2027-02-01",
            target_on="2027-01-01",
        )


def test_steps_complete_in_order(store: Store, customer: Customer) -> None:
    track = _start(store, customer)
    with pytest.raises(BlockedError, match="earlier steps still pending"):
        _complete(store, track.id, "contract-signed")
    with pytest.raises(BlockedError, match="cannot be waived"):
        onboarding.waive_step(
            store,
            actor=ACTOR,
            onboarding_id=track.id,
            step_key="intake-details",
            reason="skip",
            done_on="2027-01-20",
        )
    for key in REQUIRED:
        _complete(store, track.id, key)
    progress = onboarding.onboarding_progress(store, track.id)
    assert progress.score_pct == 100 and progress.next_step == "portal-access"
    waived = onboarding.waive_step(
        store,
        actor=ACTOR,
        onboarding_id=track.id,
        step_key="portal-access",
        reason="orders by purchase order",
        done_on="2027-01-25",
    )
    assert waived.status == "waived"
    finished = _finish(store, track.id, "ready to book")
    assert finished.status == "active"


def test_finish_refused_and_abandon(store: Store, customer: Customer) -> None:
    track = _start(store, customer)
    with pytest.raises(BlockedError, match="required steps still pending"):
        _finish(store, track.id, "early")
    abandoned = onboarding.abandon_onboarding(
        store,
        actor=ACTOR,
        onboarding_id=track.id,
        note="credit references failed",
        finished_on="2027-01-29",
    )
    assert abandoned.status == "abandoned"
    history = onboarding.customer_history(store, customer.id)
    assert [row.code for row in history] == ["ONB-1"]
    restarted = _start(store, customer, code="ONB-2")
    assert restarted.status == "in_progress"


def test_register_reports(store: Store, customer: Customer) -> None:
    track = _start(store, customer)
    _complete(store, track.id, "intake-details")
    overdue = onboarding.overdue_onboardings(store, as_of="2027-02-11")
    assert overdue[0].code == "ONB-1" and overdue[0].days_overdue == 10
    assert overdue[0].next_step == "credit-check"
    summary = onboarding.onboarding_summary(store, as_of="2027-02-11")
    assert summary.in_progress == 1 and summary.overdue == 1
    assert summary.ready_to_finish == 0
    listed = onboarding.list_onboardings(store, status="in_progress")
    assert [row.code for row in listed] == ["ONB-1"]
