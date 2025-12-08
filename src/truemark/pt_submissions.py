"""Submission windows and late-result handling for PT rounds.

A result reported after its deadline stays flagged late until a
named person accepts it with a reason. Extensions move a deadline
forwards only, so a window cannot be rewritten to hide lateness.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.proficiency import get_round
from truemark.pt_participants import PtParticipant, get_participant, list_participants
from truemark.store import Store
from truemark.validation import require_text


class SubmissionRow(NamedTuple):
    participant_code: str
    position: int
    participant_status: str
    deadline: date | None
    reported_on: date | None
    state: str
    days_late: int
    days_remaining: int | None


def _reported_on(store: Store, participant: PtParticipant) -> date | None:
    row = store.query_one(
        "SELECT reported_on FROM pt_results WHERE round_id = ? AND participant_code = ?",
        (participant.round_id, participant.participant_code),
    )
    return date.fromisoformat(str(row["reported_on"])) if row is not None else None


def set_deadline(store: Store, *, actor: str, participant_id: int, deadline: str) -> PtParticipant:
    """Set or extend a deadline; moving it backwards refuses."""
    day = parse_date("deadline", deadline)
    with store.mutation(actor) as actor:
        participant = get_participant(store, participant_id)
        pt_round = get_round(store, participant.round_id)
        if pt_round.status == "closed":
            raise BlockedError(f"PT round {pt_round.code} is closed; deadlines are frozen")
        if participant.status == "withdrawn":
            raise BlockedError(f"participant {participant.participant_code} has withdrawn")
        current = participant.submission_deadline
        if current is not None and day <= current:
            raise ValidationError(f"deadline {day} does not extend the current deadline {current}")
        if pt_round.opened_on is not None and day < pt_round.opened_on:
            raise ValidationError("deadline is before the round opened")
        records.update_fields(
            store, "pt_participants", participant_id, {"submission_deadline": day.isoformat()}
        )
        records.audit_change(
            store,
            actor,
            "pt_participant.deadline",
            "pt_round",
            participant.round_id,
            f"{participant.participant_code} due {day.isoformat()}",
        )
    return get_participant(store, participant_id)


def accept_late(
    store: Store, *, actor: str, participant_id: int, accepted_on: str, reason: str
) -> PtParticipant:
    """Accept an actually-late result, naming who accepted it and why."""
    day = parse_date("accepted_on", accepted_on)
    cleaned = require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        participant = get_participant(store, participant_id)
        reported = _reported_on(store, participant)
        if reported is None:
            raise BlockedError(f"participant {participant.participant_code} has not reported")
        deadline = participant.submission_deadline
        if deadline is None or reported <= deadline:
            raise BlockedError(
                f"participant {participant.participant_code} reported on time;"
                " no late acceptance is needed"
            )
        if participant.late_accepted_on is not None:
            raise BlockedError(
                f"participant {participant.participant_code} was already accepted late"
                f" on {participant.late_accepted_on}"
            )
        if day < reported:
            raise ValidationError(f"accepted_on {day} is before the report {reported}")
        records.update_fields(
            store,
            "pt_participants",
            participant_id,
            {
                "late_accepted_on": day.isoformat(),
                "late_accepted_by": actor,
                "late_reason": cleaned,
            },
        )
        records.audit_change(
            store,
            actor,
            "pt_participant.late_accepted",
            "pt_round",
            participant.round_id,
            f"{participant.participant_code}: {cleaned}",
        )
    return get_participant(store, participant_id)


def submission_row(store: Store, participant: PtParticipant, *, as_of: date) -> SubmissionRow:
    """One participant's window state as of a date."""
    reported = _reported_on(store, participant)
    deadline = participant.submission_deadline
    days_late = 0
    if reported is not None and deadline is not None and reported > deadline:
        days_late = (reported - deadline).days
    if participant.status == "withdrawn":
        state = "withdrawn"
    elif reported is not None and days_late and participant.late_accepted_on is not None:
        state = "submitted_late_accepted"
    elif reported is not None and days_late:
        state = "submitted_late"
    elif reported is not None:
        state = "submitted_on_time"
    elif deadline is not None and as_of > deadline:
        state = "overdue"
        days_late = (as_of - deadline).days
    elif deadline is not None and (deadline - as_of).days <= 7:
        state = "due_soon"
    else:
        state = "awaiting"
    remaining = (deadline - as_of).days if deadline is not None and reported is None else None
    return SubmissionRow(
        participant_code=participant.participant_code,
        position=participant.circulation_position,
        participant_status=participant.status,
        deadline=deadline,
        reported_on=reported,
        state=state,
        days_late=days_late,
        days_remaining=remaining,
    )


def submission_board(store: Store, round_id: int, *, as_of: date) -> list[SubmissionRow]:
    return [submission_row(store, p, as_of=as_of) for p in list_participants(store, round_id)]
