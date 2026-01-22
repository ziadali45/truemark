"""Hold/release/confirm decisions on flagged outlier reviews."""

import pytest

from helpers import ACTOR, complete_job, make_job, make_point
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.measurements import record_reading
from truemark.outlier_review import open_reviews, review_point
from truemark.outlier_workflow import confirm_review, hold_review, release_review
from truemark.replicates import add_replicate
from truemark.store import Store

WILD = ("10.0", "10.1", "9.9", "10.2", "9.8", "14.5")


def _flagged(store: Store) -> tuple[int, int, list[int]]:
    job = make_job(store)
    point = make_point(store, job.id)
    for value in WILD:
        add_replicate(
            store,
            actor=ACTOR,
            point_id=point.id,
            phase="as_found",
            value=value,
            recorded_on="2026-12-05",
        )
    rows = review_point(
        store, actor=ACTOR, point_id=point.id, phase="as_found", reviewed_on="2026-12-06"
    )
    return job.id, point.id, [row.id for row in rows]


def test_hold_parks_review_and_still_blocks(store: Store) -> None:
    job_id, _point_id, review_ids = _flagged(store)
    held = hold_review(
        store,
        actor="bob",
        review_id=review_ids[0],
        decided_on="2026-12-07",
        note="checking fixture seating",
    )
    assert held.status == "held"
    assert held.decided_on is None and held.decided_by == ""
    assert held.decision_note == "checking fixture seating"
    assert [row.id for row in open_reviews(store, job_id)] == review_ids
    with pytest.raises(InvalidTransitionError, match="only a flagged review can be held"):
        hold_review(store, actor="bob", review_id=review_ids[0], decided_on="2026-12-08")


def test_release_needs_second_person_and_note(store: Store) -> None:
    _job_id, _point_id, review_ids = _flagged(store)
    with pytest.raises(BlockedError, match="second person"):
        release_review(
            store,
            actor=ACTOR,
            review_id=review_ids[0],
            decided_on="2026-12-07",
            note="looks fine to me",
        )
    with pytest.raises(ValidationError, match="note"):
        release_review(
            store, actor="bob", review_id=review_ids[0], decided_on="2026-12-07", note="  "
        )
    released = release_review(
        store,
        actor="bob",
        review_id=review_ids[0],
        decided_on="2026-12-07",
        note="re-measured three times within 0.05; scatter is honest",
    )
    assert released.status == "released"
    assert released.decided_by == "bob"
    assert released.decided_on is not None
    assert released.decided_on.isoformat() == "2026-12-07"
    with pytest.raises(InvalidTransitionError, match="only a flagged or held"):
        release_review(
            store, actor="carol", review_id=review_ids[0], decided_on="2026-12-08", note="again"
        )


def test_confirm_then_job_completes(store: Store) -> None:
    job_id, point_id, review_ids = _flagged(store)
    for review_id in review_ids:
        confirmed = confirm_review(
            store,
            actor=ACTOR,
            review_id=review_id,
            decided_on="2026-12-07",
            note="14.5 was a dropped digit; excluded from reported value",
        )
        assert confirmed.status == "confirmed"
    assert open_reviews(store, job_id) == []
    record_reading(store, actor=ACTOR, point_id=point_id, phase="as_found", value="10.0")
    record_reading(store, actor=ACTOR, point_id=point_id, phase="as_left", value="10.1")
    completed = complete_job(store, job_id)
    assert completed.status.value == "completed"


def test_decision_before_review_refused(store: Store) -> None:
    _job_id, _point_id, review_ids = _flagged(store)
    with pytest.raises(ValidationError, match="before reviewed_on"):
        confirm_review(
            store, actor=ACTOR, review_id=review_ids[0], decided_on="2026-12-01", note="too early"
        )
    with pytest.raises(ValidationError, match="before reviewed_on"):
        hold_review(store, actor=ACTOR, review_id=review_ids[0], decided_on="2026-12-01")
