"""Interval review history: freeze advice, decide, apply."""

import pytest

from helpers import ACTOR, make_completed_job, seeded_instrument
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.instruments import get_instrument
from truemark.interval_decisions import decide_review, history_summary
from truemark.interval_history import IntervalReview, list_reviews, record_review
from truemark.store import Store


def _record(store: Store, code: str, instrument_id: int) -> IntervalReview:
    return record_review(
        store, actor=ACTOR, code=code, instrument_id=instrument_id, reviewed_on="2026-12-20"
    )


def _decide(
    store: Store, review_id: int, decision: str, on: str, note: str | None = None
) -> IntervalReview:
    return decide_review(
        store, actor=ACTOR, review_id=review_id, decision=decision, decided_on=on, note=note
    )


def test_record_and_apply_keep_review(store: Store) -> None:
    instrument = seeded_instrument(store)
    review = _record(store, "IR-1", instrument.id)
    assert review.decision == "pending"
    assert review.current_months == 12
    assert review.action == "keep"
    decided = _decide(store, review.id, "applied", "2026-12-21", "evidence accepted")
    assert decided.decision == "applied"
    assert decided.decided_by == ACTOR
    assert get_instrument(store, instrument.id).interval_months == 12
    with pytest.raises(InvalidTransitionError, match="not pending"):
        _decide(store, review.id, "rejected", "2026-12-22")


def test_apply_shortens_after_bad_as_found(store: Store) -> None:
    job = make_completed_job(store, as_left="10.1")
    instrument_id = job.instrument_id
    review = _record(store, "IR-2", instrument_id)
    # as_found 10.9 against tolerance 0.5: ratio 1.8, advice shortens.
    assert review.action == "shorten"
    assert review.recommended_months == 6
    _decide(store, review.id, "applied", "2026-12-21")
    instrument = get_instrument(store, instrument_id)
    assert instrument.interval_months == 6
    assert instrument.next_due_on is not None
    summary = history_summary(store, instrument_id)
    assert summary.applied == 1
    assert summary.shortenings == 1
    assert summary.net_months_change == -6


def test_reject_and_validation(store: Store) -> None:
    instrument = seeded_instrument(store)
    review = _record(store, "IR-3", instrument.id)
    with pytest.raises(ValidationError, match="decision must be one of"):
        _decide(store, review.id, "maybe", "2026-12-21")
    with pytest.raises(ConflictError, match="before reviewed_on"):
        _decide(store, review.id, "rejected", "2026-12-19")
    _decide(store, review.id, "rejected", "2026-12-21")
    assert [item.code for item in list_reviews(store, decision="rejected")] == ["IR-3"]
    with pytest.raises(ValidationError, match="unknown interval review status"):
        list_reviews(store, decision="bogus")
