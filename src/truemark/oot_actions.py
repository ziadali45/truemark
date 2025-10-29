"""Follow-up actions on an OOT case, with owners and due dates.

Deciding to recall certificates or repeat a calibration creates
work that outlives the decision meeting. Each action names one
owner and one due date; completing or cancelling records who and
when, and an open action blocks case closure. The overdue report
is the queue a quality manager actually chases: open actions past
their due date, oldest first, with the case they belong to.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import InvalidTransitionError, ValidationError
from truemark.oot_cases import get_case as fetch_case
from truemark.oot_workflow import require_open_case
from truemark.records import audit_change, from_row, get_record, insert_fields, list_filtered
from truemark.store import Store
from truemark.validation import optional_choice, optional_text, require_text

ACTION_STATUSES = ("open", "done", "cancelled")


class OotAction(NamedTuple):
    id: int
    case_id: int
    title: str
    owner: str
    due_on: date
    status: str
    created_by: str
    created_on: date
    completed_by: str = ""
    completed_on: date | None = None
    completion_note: str = ""


class OverdueAction(NamedTuple):
    id: int
    case_code: str
    title: str
    owner: str
    due_on: date
    days_overdue: int


def add_action(
    store: Store, *, actor: str, case_id: int, title: str, owner: str, due_on: str, created_on: str
) -> OotAction:
    """Add an owned, dated follow-up to an open case."""
    heading = require_text("title", title, max_length=200)
    responsible = require_text("owner", owner, max_length=64)
    due, created = parse_date("due_on", due_on), parse_date("created_on", created_on)
    if due < created:
        raise ValidationError(f"due_on {due} is before created_on {created}")
    with store.mutation(actor) as actor:
        case = require_open_case(store, case_id, "add actions to")
        if created < case.opened_on:
            raise ValidationError(f"created_on {created} is before opened_on {case.opened_on}")
        action_id = insert_fields(
            store,
            "oot_actions",
            dict(
                case_id=case_id,
                title=heading,
                owner=responsible,
                due_on=due.isoformat(),
                created_by=actor,
                created_on=created.isoformat(),
            ),
        )
        audit_change(
            store,
            actor,
            "oot.action_add",
            "oot_case",
            case_id,
            f"{case.code}:{heading}:{responsible}",
        )
    return get_action(store, action_id)


_ACTION_COLUMNS = (
    "id, case_id, title, owner, due_on, status, created_by, created_on,"
    " completed_by, completed_on, completion_note"
)


def get_action(store: Store, action_id: int) -> OotAction:
    return get_record(store, OotAction, "oot_actions", _ACTION_COLUMNS, action_id, "OOT action")


def list_actions(store: Store, case_id: int, *, status: str | None = None) -> list[OotAction]:
    fetch_case(store, case_id)
    chosen = optional_choice("status", status, ACTION_STATUSES)
    return list_filtered(
        store,
        OotAction,
        "oot_actions",
        _ACTION_COLUMNS,
        [("case_id", case_id), ("status", chosen)],
        "due_on, id",
    )


def finish_action(
    store: Store, *, actor: str, action_id: int, outcome: str, on: str, note: str | None = None
) -> OotAction:
    """Mark an open action done or cancelled, with the day it ended."""
    if outcome not in ("done", "cancelled"):
        raise ValidationError(f"outcome must be 'done' or 'cancelled', got {outcome!r}")
    finished = parse_date("on", on)
    with store.mutation(actor) as actor:
        action = get_action(store, action_id)
        if action.status != "open":
            raise InvalidTransitionError(f"OOT action {action.id} is {action.status}, not open")
        if finished < action.created_on:
            raise ValidationError(f"on {finished} is before created_on {action.created_on}")
        store.execute(
            "UPDATE oot_actions SET status = ?, completed_by = ?, completed_on = ?, "
            "completion_note = ? WHERE id = ?",
            (outcome, actor, finished.isoformat(), optional_text("note", note), action_id),
        )
        audit_change(
            store, actor, f"oot.action_{outcome}", "oot_case", action.case_id, action.title
        )
    return get_action(store, action_id)


def overdue_actions(store: Store, *, as_of: str) -> list[OverdueAction]:
    """Open actions past due on a day, most overdue first."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        """
        SELECT act.id, cs.code AS case_code, act.title, act.owner, act.due_on,
               CAST(julianday(?) - julianday(act.due_on) AS INTEGER) AS days_overdue
        FROM oot_actions act JOIN oot_cases cs ON cs.id = act.case_id
        WHERE act.status = 'open' AND act.due_on < ?
        ORDER BY act.due_on, act.id
        """,
        (day.isoformat(), day.isoformat()),
    )
    return [from_row(OverdueAction, row) for row in rows]
