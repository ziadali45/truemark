"""Sample circulation movements for interlaboratory rounds.

The artefact moves strictly in enrolment order: dispatch to the
next laboratory is refused while an earlier holder still has it,
so the chain of custody is never ambiguous. Withdrawal frees a
position without renumbering the laboratories behind it.
"""

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.proficiency import get_round
from truemark.pt_participants import PtParticipant, get_participant, list_participants
from truemark.store import Store
from truemark.validation import require_text


def _move(
    store: Store,
    *,
    actor: str,
    participant_id: int,
    from_status: str,
    to_status: str,
    column: str,
    on: str,
) -> PtParticipant:
    day = parse_date("on", on)
    with store.mutation(actor) as actor:
        participant = get_participant(store, participant_id)
        pt_round = get_round(store, participant.round_id)
        if pt_round.status == "closed":
            raise BlockedError(f"PT round {pt_round.code} is closed; circulation is over")
        records.require_status(
            "PT participant", participant.participant_code, participant.status, from_status
        )
        previous = {
            "sample_dispatched_on": pt_round.opened_on,
            "sample_received_on": participant.sample_dispatched_on,
            "sample_returned_on": participant.sample_received_on,
        }[column]
        if previous is not None and day < previous:
            raise ValidationError(f"{column} {day} is before {previous}")
        if to_status == "dispatched":
            _require_turn(store, participant)
        records.update_fields(
            store, "pt_participants", participant_id, {"status": to_status, column: day.isoformat()}
        )
        records.audit_change(
            store,
            actor,
            f"pt_participant.{to_status}",
            "pt_round",
            participant.round_id,
            f"{pt_round.code}:{participant.participant_code}",
        )
    return get_participant(store, participant_id)


def _require_turn(store: Store, participant: PtParticipant) -> None:
    """Refuse dispatch while an earlier laboratory still holds the sample."""
    for earlier in list_participants(store, participant.round_id):
        if earlier.circulation_position >= participant.circulation_position:
            break
        if earlier.status not in ("returned", "withdrawn"):
            raise BlockedError(
                f"sample is with {earlier.participant_code} at position"
                f" {earlier.circulation_position} ({earlier.status});"
                f" {participant.participant_code} must wait its turn"
            )


def dispatch_sample(
    store: Store, *, actor: str, participant_id: int, dispatched_on: str
) -> PtParticipant:
    return _move(
        store,
        actor=actor,
        participant_id=participant_id,
        from_status="enrolled",
        to_status="dispatched",
        column="sample_dispatched_on",
        on=dispatched_on,
    )


def receive_sample(
    store: Store, *, actor: str, participant_id: int, received_on: str
) -> PtParticipant:
    return _move(
        store,
        actor=actor,
        participant_id=participant_id,
        from_status="dispatched",
        to_status="received",
        column="sample_received_on",
        on=received_on,
    )


def return_sample(
    store: Store, *, actor: str, participant_id: int, returned_on: str
) -> PtParticipant:
    return _move(
        store,
        actor=actor,
        participant_id=participant_id,
        from_status="received",
        to_status="returned",
        column="sample_returned_on",
        on=returned_on,
    )


def withdraw_participant(
    store: Store, *, actor: str, participant_id: int, reason: str
) -> PtParticipant:
    """Withdraw before return; the position stays vacant, never reused."""
    cleaned = require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        participant = get_participant(store, participant_id)
        if participant.status in ("returned", "withdrawn"):
            raise BlockedError(
                f"participant {participant.participant_code} is {participant.status}"
                " and cannot withdraw"
            )
        records.update_fields(store, "pt_participants", participant_id, {"status": "withdrawn"})
        records.audit_change(
            store,
            actor,
            "pt_participant.withdraw",
            "pt_round",
            participant.round_id,
            f"{participant.participant_code}: {cleaned}",
        )
    return get_participant(store, participant_id)
