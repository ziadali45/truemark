"""Risk decision and customer notification for an OOT case.

The sequence is deliberate and each step refuses to run out of
order: assess the impact first, then decide the risk, then tell the
customer when the decision obliges it. A ``no_impact`` decision is
a real decision — it needs the same recorded reasoning as a recall
— but it is the only one that does not require notifying the
customer, because nothing they received is being called into
question. Closure and nonconformance linking live in oot_closure.
"""

from truemark.dates import parse_date
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.oot_cases import DECISIONS, NOTIFY_CHANNELS, NOTIFYING_DECISIONS, OotCase, get_case
from truemark.records import audit_change, count_where, update_fields
from truemark.store import Store
from truemark.validation import require_choice, require_text


def require_open_case(store: Store, case_id: int, verb: str) -> OotCase:
    """The case, refusing every workflow verb once it is closed."""
    case = get_case(store, case_id)
    if case.status == "closed":
        raise InvalidTransitionError(f"OOT case {case.code} is closed; cannot {verb}")
    return case


def decide_case(
    store: Store, *, actor: str, case_id: int, decision: str, decided_on: str, note: str
) -> OotCase:
    """Record the risk decision; an assessment must exist first."""
    chosen = require_choice("decision", decision, DECISIONS)
    decided = parse_date("decided_on", decided_on)
    reasoning = require_text("note", note, max_length=1000)
    with store.mutation(actor) as actor:
        case = require_open_case(store, case_id, "decide")
        if case.decision:
            raise ConflictError(f"OOT case {case.code} already decided: {case.decision}")
        if decided < case.opened_on:
            raise ValidationError(f"decided_on {decided} is before opened_on {case.opened_on}")
        assessed = count_where(
            store, "SELECT COUNT(*) FROM oot_assessments WHERE case_id = ?", (case_id,)
        )
        if assessed == 0:
            raise InvalidTransitionError(
                f"OOT case {case.code} has no impact assessment; assess before deciding"
            )
        fields = dict(
            decision=chosen,
            decided_by=actor,
            decided_on=decided.isoformat(),
            decision_note=reasoning,
        )
        update_fields(store, "oot_cases", case_id, fields)
        audit_change(store, actor, "oot.decide", "oot_case", case_id, f"{case.code}:{chosen}")
    return get_case(store, case_id)


def record_notification(
    store: Store, *, actor: str, case_id: int, channel: str, notified_on: str
) -> OotCase:
    """Record that the customer was told, and how."""
    via = require_choice("channel", channel, NOTIFY_CHANNELS)
    notified = parse_date("notified_on", notified_on)
    with store.mutation(actor) as actor:
        case = require_open_case(store, case_id, "notify")
        if case.decision not in NOTIFYING_DECISIONS:
            raise InvalidTransitionError(
                f"OOT case {case.code} decision {case.decision or 'pending'} "
                "does not require customer notification"
            )
        if case.notified_on is not None:
            raise ConflictError(
                f"OOT case {case.code} customer already notified "
                f"on {case.notified_on} via {case.notify_channel}"
            )
        if case.decided_on is not None and notified < case.decided_on:
            raise ValidationError(f"notified_on {notified} is before decided_on {case.decided_on}")
        fields = dict(notified_by=actor, notified_on=notified.isoformat(), notify_channel=via)
        update_fields(store, "oot_cases", case_id, fields)
        audit_change(store, actor, "oot.notify", "oot_case", case_id, f"{case.code}:{via}")
    return get_case(store, case_id)
