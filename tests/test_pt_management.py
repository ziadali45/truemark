"""PT participant enrolment and sample circulation."""

from datetime import date

import pytest

from helpers import ACTOR, make_pt_round
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.proficiency import close_round
from truemark.pt_circulation import (
    dispatch_sample,
    receive_sample,
    return_sample,
    withdraw_participant,
)
from truemark.pt_participants import enroll_participant, list_participants
from truemark.pt_submissions import set_deadline
from truemark.store import Store


def enroll(store: Store, round_id: int, code: str, **kw: object) -> int:
    participant = enroll_participant(
        store,
        actor=ACTOR,
        round_id=round_id,
        participant_code=code,
        **kw,  # type: ignore[arg-type]
    )
    return participant.id


def test_enrolment_positions_and_refusals(store: Store) -> None:
    pt_round = make_pt_round(store)
    first = enroll(store, pt_round.id, "LAB-A", submission_deadline="2026-12-01")
    second = enroll(store, pt_round.id, "LAB-B")
    rows = list_participants(store, pt_round.id)
    assert [row.circulation_position for row in rows] == [1, 2]
    assert rows[0].submission_deadline == date(2026, 12, 1)
    assert (first, second) == (rows[0].id, rows[1].id)
    with pytest.raises(ConflictError, match="already enrolled"):
        enroll(store, pt_round.id, "LAB-A")
    with pytest.raises(ConflictError, match="position 2 is held"):
        enroll(store, pt_round.id, "LAB-C", circulation_position=2)
    with pytest.raises(ValidationError, match="before the round opened"):
        enroll(store, pt_round.id, "LAB-D", submission_deadline="2026-10-01")
    with pytest.raises(ValidationError):
        list_participants(store, pt_round.id, status="lost")


def test_circulation_order_and_dates(store: Store) -> None:
    pt_round = make_pt_round(store)
    first = enroll(store, pt_round.id, "LAB-A")
    second = enroll(store, pt_round.id, "LAB-B")
    with pytest.raises(BlockedError, match="must wait its turn"):
        dispatch_sample(store, actor=ACTOR, participant_id=second, dispatched_on="2026-11-03")
    dispatch_sample(store, actor=ACTOR, participant_id=first, dispatched_on="2026-11-03")
    with pytest.raises(ValidationError, match="before"):
        receive_sample(store, actor=ACTOR, participant_id=first, received_on="2026-11-02")
    receive_sample(store, actor=ACTOR, participant_id=first, received_on="2026-11-05")
    returned = return_sample(store, actor=ACTOR, participant_id=first, returned_on="2026-11-12")
    assert returned.status == "returned"
    dispatch_sample(store, actor=ACTOR, participant_id=second, dispatched_on="2026-11-13")
    with pytest.raises(BlockedError, match="cannot withdraw"):
        withdraw_participant(store, actor=ACTOR, participant_id=first, reason="done anyway")
    withdrawn = withdraw_participant(
        store, actor=ACTOR, participant_id=second, reason="instrument down"
    )
    assert withdrawn.status == "withdrawn"


def test_closed_round_freezes_management(store: Store) -> None:
    pt_round = make_pt_round(store)
    participant = enroll(store, pt_round.id, "LAB-A")
    close_round(store, actor=ACTOR, round_id=pt_round.id, closed_on="2026-12-20")
    with pytest.raises(BlockedError, match="enrolment is over"):
        enroll(store, pt_round.id, "LAB-B")
    with pytest.raises(BlockedError, match="circulation is over"):
        dispatch_sample(store, actor=ACTOR, participant_id=participant, dispatched_on="2026-12-21")
    with pytest.raises(BlockedError, match="deadlines are frozen"):
        set_deadline(store, actor=ACTOR, participant_id=participant, deadline="2027-01-10")
