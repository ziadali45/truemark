"""Independent verification of completed CAPA actions.

Verification is separated from completion on purpose: the owner
asserts the work is done, a different person asserts it worked.
Self-verification is refused, and verification cannot predate
completion. Cancelling is only possible while an action is still
open; once work is done it must be verified or superseded by a
new action, never quietly erased from the register.
"""

from truemark import records
from truemark.capa_actions import CapaAction, get_action
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text


def verify_action(
    store: Store, *, actor: str, action_id: int, verified_on: str, note: str = ""
) -> CapaAction:
    verified = parse_date("verified_on", verified_on)
    with store.mutation(actor) as actor:
        action = get_action(store, action_id)
        records.require_status("CAPA", action.code, action.status, "done")
        if actor == action.owner:
            raise BlockedError("CAPA verification must be by someone other than the owner")
        if action.completed_on is not None and verified < action.completed_on:
            raise ValidationError("verified_on is before completed_on")
        records.update_fields(
            store,
            "capa_actions",
            action_id,
            {
                "status": "verified",
                "verified_by": actor,
                "verified_on": verified.isoformat(),
                "verification_note": optional_text("note", note, max_length=1000),
            },
        )
        records.audit_change(store, actor, "capa.verify", "capa_action", action_id, action.code)
    return get_action(store, action_id)


def cancel_action(store: Store, *, actor: str, action_id: int, reason: str = "") -> CapaAction:
    with store.mutation(actor) as actor:
        action = get_action(store, action_id)
        records.require_status("CAPA", action.code, action.status, "open")
        records.update_fields(store, "capa_actions", action_id, {"status": "cancelled"})
        detail = optional_text("reason", reason) or action.code
        records.audit_change(store, actor, "capa.cancel", "capa_action", action_id, detail)
    return get_action(store, action_id)
