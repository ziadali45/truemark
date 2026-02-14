"""Interlaboratory round participants and sample circulation.

A participant enrols at a fixed circulation position; the artefact
travels in that order, so dispatch to one laboratory waits until
the previous holder has returned it (or withdrawn). Dates must
move forwards through dispatch, receipt and return, and a closed
round accepts no new enrolments or movements.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.proficiency import get_round
from truemark.store import Store
from truemark.validation import optional_text, require_code, require_positive_int

_COLUMNS = (
    "id, round_id, participant_code, participant_name, is_own_lab,"
    " circulation_position, status, sample_dispatched_on, sample_received_on,"
    " sample_returned_on, submission_deadline, late_accepted_on,"
    " late_accepted_by, late_reason"
)
STATUSES = ("enrolled", "dispatched", "received", "returned", "withdrawn")


class PtParticipant(NamedTuple):
    id: int
    round_id: int
    participant_code: str
    participant_name: str
    is_own_lab: bool
    circulation_position: int
    status: str
    sample_dispatched_on: date | None = None
    sample_received_on: date | None = None
    sample_returned_on: date | None = None
    submission_deadline: date | None = None
    late_accepted_on: date | None = None
    late_accepted_by: str = ""
    late_reason: str = ""


def participant_fields(
    round_id: int, code: str, participant_name: str, is_own_lab: bool
) -> dict[str, object]:
    """The identity columns enrolment and result rows share verbatim."""
    return {
        "round_id": round_id,
        "participant_code": code,
        "participant_name": optional_text("participant_name", participant_name, max_length=160),
        "is_own_lab": 1 if is_own_lab else 0,
    }


def get_participant(store: Store, participant_id: int) -> PtParticipant:
    return records.get_record(
        store, PtParticipant, "pt_participants", _COLUMNS, participant_id, "PT participant"
    )


def list_participants(
    store: Store, round_id: int, *, status: str | None = None
) -> list[PtParticipant]:
    get_round(store, round_id)
    records.validate_status("PT participant", status, STATUSES)
    where, params = records.where_clause([("round_id", round_id), ("status", status)])
    return records.list_records(
        store,
        PtParticipant,
        f"SELECT {_COLUMNS} FROM pt_participants{where} ORDER BY circulation_position",
        params,
    )


def enroll_participant(
    store: Store,
    *,
    actor: str,
    round_id: int,
    participant_code: str,
    participant_name: str = "",
    is_own_lab: bool = False,
    circulation_position: int | None = None,
    submission_deadline: str | None = None,
) -> PtParticipant:
    """Enrol at an explicit position or the next free slot in order."""
    code = require_code("participant_code", participant_code)
    deadline = optional_date("submission_deadline", submission_deadline)
    if circulation_position is not None:
        require_positive_int("circulation_position", circulation_position, maximum=500)
    with store.mutation(actor) as actor:
        pt_round = get_round(store, round_id)
        if pt_round.status == "closed":
            raise BlockedError(f"PT round {pt_round.code} is closed; enrolment is over")
        opened = pt_round.opened_on
        if deadline is not None and opened is not None and deadline < opened:
            raise ValidationError("submission_deadline is before the round opened")
        clash = store.query_one(
            "SELECT id FROM pt_participants WHERE round_id = ? AND participant_code = ?",
            (round_id, code),
        )
        if clash is not None:
            raise ConflictError(f"participant {code} is already enrolled in {pt_round.code}")
        position = circulation_position
        if position is None:
            row = store.query_one(
                "SELECT COALESCE(MAX(circulation_position), 0) + 1 AS next"
                " FROM pt_participants WHERE round_id = ?",
                (round_id,),
            )
            position = int(row["next"]) if row is not None else 1
        taken = store.query_one(
            "SELECT participant_code FROM pt_participants"
            " WHERE round_id = ? AND circulation_position = ?",
            (round_id, position),
        )
        if taken is not None:
            raise ConflictError(
                f"circulation position {position} is held by {taken['participant_code']}"
            )
        participant_id = records.insert_fields(
            store,
            "pt_participants",
            {
                **participant_fields(round_id, code, participant_name, is_own_lab),
                "circulation_position": position,
                "submission_deadline": deadline.isoformat() if deadline else None,
            },
        )
        records.audit_change(
            store, actor, "pt_participant.enroll", "pt_round", round_id, f"{pt_round.code}:{code}"
        )
    return get_participant(store, participant_id)
