"""PT submission windows, late acceptance and the management report."""

from datetime import date

import pytest

from helpers import ACTOR, make_pt_round
from test_pt_management import enroll
from truemark.errors import BlockedError, ValidationError
from truemark.proficiency_results import record_result
from truemark.pt_circulation import dispatch_sample, withdraw_participant
from truemark.pt_round_report import (
    management_report,
    management_summary,
    overdue_participants,
)
from truemark.pt_submissions import accept_late, set_deadline, submission_board
from truemark.store import Store


def _result(store: Store, round_id: int, code: str, value: str, reported: str) -> None:
    record_result(
        store,
        actor=ACTOR,
        round_id=round_id,
        participant_code=code,
        value=value,
        uncertainty="0.03",
        reported_on=reported,
    )


def _accept(store: Store, participant: int, on: str) -> object:
    return accept_late(
        store,
        actor=ACTOR,
        participant_id=participant,
        accepted_on=on,
        reason="courier delay",
    )


def test_deadline_extension_and_late_acceptance(store: Store) -> None:
    pt_round = make_pt_round(store)
    participant = enroll(store, pt_round.id, "LAB-A", submission_deadline="2026-12-01")
    with pytest.raises(ValidationError, match="does not extend"):
        set_deadline(store, actor=ACTOR, participant_id=participant, deadline="2026-11-20")
    set_deadline(store, actor=ACTOR, participant_id=participant, deadline="2026-12-10")
    with pytest.raises(BlockedError, match="has not reported"):
        _accept(store, participant, "2026-12-15")
    _result(store, pt_round.id, "LAB-A", "100.10", "2026-12-14")
    board = submission_board(store, pt_round.id, as_of=date(2026, 12, 15))
    assert board[0].state == "submitted_late"
    assert board[0].days_late == 4
    with pytest.raises(ValidationError, match="before the report"):
        _accept(store, participant, "2026-12-13")
    accepted = _accept(store, participant, "2026-12-15")
    assert accepted.late_accepted_by == ACTOR  # type: ignore[attr-defined]
    board = submission_board(store, pt_round.id, as_of=date(2026, 12, 16))
    assert board[0].state == "submitted_late_accepted"
    with pytest.raises(BlockedError, match="already accepted late"):
        _accept(store, participant, "2026-12-16")


def test_on_time_result_needs_no_late_acceptance(store: Store) -> None:
    pt_round = make_pt_round(store)
    participant = enroll(store, pt_round.id, "LAB-A", submission_deadline="2026-12-01")
    _result(store, pt_round.id, "LAB-A", "99.95", "2026-11-20")
    with pytest.raises(BlockedError, match="reported on time"):
        _accept(store, participant, "2026-11-21")
    board = submission_board(store, pt_round.id, as_of=date(2026, 11, 25))
    assert board[0].state == "submitted_on_time"


def test_window_states_awaiting_due_soon_withdrawn(store: Store) -> None:
    pt_round = make_pt_round(store)
    enroll(store, pt_round.id, "LAB-A", submission_deadline="2027-02-01")
    enroll(store, pt_round.id, "LAB-B", submission_deadline="2026-12-05")
    third = enroll(store, pt_round.id, "LAB-C", submission_deadline="2026-12-01")
    withdraw_participant(store, actor=ACTOR, participant_id=third, reason="no capacity")
    board = submission_board(store, pt_round.id, as_of=date(2026, 12, 1))
    states = {row.participant_code: row.state for row in board}
    assert states == {"LAB-A": "awaiting", "LAB-B": "due_soon", "LAB-C": "withdrawn"}
    with pytest.raises(BlockedError, match="has withdrawn"):
        set_deadline(store, actor=ACTOR, participant_id=third, deadline="2027-01-01")


def test_management_report_and_overdue(store: Store) -> None:
    pt_round = make_pt_round(store)
    first = enroll(store, pt_round.id, "LAB-A", submission_deadline="2026-12-01")
    enroll(store, pt_round.id, "LAB-B", submission_deadline="2026-12-01")
    dispatch_sample(store, actor=ACTOR, participant_id=first, dispatched_on="2026-11-03")
    _result(store, pt_round.id, "LAB-A", "100.05", "2026-11-20")
    _result(store, pt_round.id, "LEGACY", "100.40", "2026-11-21")
    rows = management_report(store, pt_round.id, as_of=date(2026, 12, 10))
    by_code = {row.participant_code: row for row in rows}
    assert by_code["LAB-A"].verdict == "satisfactory"
    assert by_code["LAB-A"].holds_sample
    assert by_code["LAB-B"].submission_state == "overdue"
    assert by_code["LAB-B"].days_late == 9
    assert by_code["LEGACY"].participant_status == "unenrolled"
    summary = management_summary(store, pt_round.id, as_of=date(2026, 12, 10))
    assert summary.enrolled == 2
    assert summary.overdue == 1
    assert summary.sample_with == "LAB-A"
    overdue = overdue_participants(store, as_of=date(2026, 12, 10))
    assert [row.participant_code for row in overdue] == ["LAB-B"]
