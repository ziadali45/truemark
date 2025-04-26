"""Interval review history: freeze advice, decide, apply."""

import pytest

from helpers import ACTOR, make_completed_job, make_customer, make_instrument
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.instruments import get_instrument
from truemark.interval_decisions import decide_review, history_summary
from truemark.interval_history import list_reviews, record_review
from truemark.store import Store


def test_record_and_apply_keep_review(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    review = record_review(
        store,
        actor=ACTOR,
        code="IR-1",
        instrument_id=instrument.id,
        reviewed_on="2026-12-20",
    )
    assert review.decision == "pending"
    assert review.current_months == 12
    assert review.action == "keep"
    decided = decide_review(
        store,
        actor=ACTOR,
        review_id=review.id,
        decision="applied",
        decided_on="2026-12-21",
        note="evidence accepted",
    )
    assert decided.decision == "applied"
    assert decided.decided_by == ACTOR
    assert get_instrument(store, instrument.id).interval_months == 12
    with pytest.raises(InvalidTransitionError, match="not pending"):
        decide_review(
            store,
            actor=ACTOR,
            review_id=review.id,
            decision="rejected",
            decided_on="2026-12-22",
        )


def test_apply_shortens_after_bad_as_found(store: Store) -> None:
    job = make_completed_job(store, as_left="10.1")
    instrument_id = job.instrument_id
    review = record_review(
        store,
        actor=ACTOR,
        code="IR-2",
        instrument_id=instrument_id,
        reviewed_on="2026-12-20",
    )
    # as_found 10.9 against tolerance 0.5: ratio 1.8, advice shortens.
    assert review.action == "shorten"
    assert review.recommended_months == 6
    decide_review(
        store,
        actor=ACTOR,
        review_id=review.id,
        decision="applied",
        decided_on="2026-12-21",
    )
    instrument = get_instrument(store, instrument_id)
    assert instrument.interval_months == 6
    assert instrument.next_due_on is not None
    summary = history_summary(store, instrument_id)
    assert summary.applied == 1
    assert summary.shortenings == 1
    assert summary.net_months_change == -6


def test_reject_and_validation(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    review = record_review(
        store,
        actor=ACTOR,
        code="IR-3",
        instrument_id=instrument.id,
        reviewed_on="2026-12-20",
    )
    with pytest.raises(ValidationError, match="decision must be one of"):
        decide_review(
            store,
            actor=ACTOR,
            review_id=review.id,
            decision="maybe",
            decided_on="2026-12-21",
        )
    with pytest.raises(ConflictError, match="before reviewed_on"):
        decide_review(
            store,
            actor=ACTOR,
            review_id=review.id,
            decision="rejected",
            decided_on="2026-12-19",
        )
    decide_review(
        store,
        actor=ACTOR,
        review_id=review.id,
        decision="rejected",
        decided_on="2026-12-21",
    )
    assert [item.code for item in list_reviews(store, decision="rejected")] == ["IR-3"]
    with pytest.raises(ValidationError, match="unknown interval review status"):
        list_reviews(store, decision="bogus")
