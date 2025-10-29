"""Per-party recall follow-up: notify, acknowledge, return.

The sequence is enforced, not advisory: acknowledgement requires a
recorded notification, a physical return requires acknowledgement,
and recalibration requires the return. Waived / not-required are
explicit dispositions with a note, never a silent skip.
"""

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.recall_cases import RecallCase, RecallParty, get_case, get_party
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_text

CHANNELS = ("email", "phone", "letter", "portal")
RETURN_STATUSES = ("returned", "recalibrated", "waived", "not_required")


def _open_party(store: Store, party_id: int) -> tuple[RecallCase, RecallParty]:
    party = get_party(store, party_id)
    case = get_case(store, party.case_id)
    if case.status != "open":
        raise ConflictError(f"recall case {case.code} is {case.status}")
    return case, party


def _update_party(store: Store, actor: str, case: RecallCase, party: RecallParty,
                  action: str, fields: dict[str, object]) -> RecallParty:
    records.update_fields(store, "recall_parties", party.id, fields)
    records.audit_change(store, actor, action, "recall_case", case.id,
                         f"{case.code}:{party.customer_code}:{party.job_code}")
    return get_party(store, party.id)


def notify_party(store: Store, *, actor: str, party_id: int, notified_on: str,
                 channel: str) -> RecallParty:
    """Record that the affected customer was told, and how."""
    require_choice("channel", channel, CHANNELS)
    day = parse_date("notified_on", notified_on)
    with store.mutation(actor) as actor:
        case, party = _open_party(store, party_id)
        if party.notified_on is not None:
            raise ConflictError(f"{party.customer_code} was already notified on "
                                f"{party.notified_on} via {party.channel}")
        if day < case.opened_on:
            raise ValidationError(f"notified_on {day} is before case opened_on "
                                  f"{case.opened_on}")
        return _update_party(store, actor, case, party, "recall_party.notify",
                             {"notified_on": day.isoformat(), "notified_by": actor,
                              "channel": channel})


def acknowledge_party(store: Store, *, actor: str, party_id: int,
                      acknowledged_on: str, acknowledged_by: str) -> RecallParty:
    """Record the customer's acknowledgement of the recall notice."""
    who = require_text("acknowledged_by", acknowledged_by, max_length=160)
    day = parse_date("acknowledged_on", acknowledged_on)
    with store.mutation(actor) as actor:
        case, party = _open_party(store, party_id)
        if party.notified_on is None:
            raise BlockedError(f"{party.customer_code} has not been notified yet")
        if party.acknowledged_on is not None:
            raise ConflictError(f"{party.customer_code} already acknowledged on "
                                f"{party.acknowledged_on}")
        if day < party.notified_on:
            raise ValidationError(f"acknowledged_on {day} is before notified_on "
                                  f"{party.notified_on}")
        return _update_party(store, actor, case, party, "recall_party.acknowledge",
                             {"acknowledged_on": day.isoformat(), "acknowledged_by": who})


def record_return(store: Store, *, actor: str, party_id: int, status: str, on: str,
                  note: str | None = None) -> RecallParty:
    """Track return, recalibration, or an explicit waiver disposition."""
    require_choice("status", status, RETURN_STATUSES)
    day = parse_date("on", on)
    cleaned_note = optional_text("note", note, max_length=1000)
    with store.mutation(actor) as actor:
        case, party = _open_party(store, party_id)
        if party.acknowledged_on is None:
            raise BlockedError(f"{party.customer_code} has not acknowledged yet")
        if party.return_status in ("recalibrated", "waived", "not_required"):
            raise ConflictError(f"{party.customer_code} is already "
                                f"{party.return_status}")
        if status == "recalibrated" and party.return_status != "returned":
            raise BlockedError("instrument must be returned before recalibration")
        if status in ("waived", "not_required") and not cleaned_note:
            raise ValidationError(f"a note is required to mark a party {status}")
        if day < party.acknowledged_on:
            raise ValidationError(f"on {day} is before acknowledged_on "
                                  f"{party.acknowledged_on}")
        if party.returned_on is not None and day < party.returned_on:
            raise ValidationError(f"on {day} is before returned_on {party.returned_on}")
        fields: dict[str, object] = {
            "return_status": status,
            "disposition_note": cleaned_note or party.disposition_note}
        if status == "returned":
            fields["returned_on"] = day.isoformat()
        if status == "recalibrated":
            fields["recalibrated_on"] = day.isoformat()
        return _update_party(store, actor, case, party, f"recall_party.{status}", fields)
