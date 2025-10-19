"""CAPA effectiveness checks: did the fix actually work?

Verification says the action was done; effectiveness, checked
after enough operating time has passed, says the problem stayed
gone. Scheduling requires a verified CAPA and explicit criteria
agreed in advance. An ineffective verdict reopens the work as a
new corrective action linked to the same finding or
nonconformance, so the register never shows a failed fix as
closed history.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.capa_actions import get_action
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import require_code, require_text


class EffectivenessCheck(NamedTuple):
    id: int
    code: str
    capa_action_id: int
    status: str
    due_on: date
    criteria: str
    scheduled_by: str
    scheduled_on: date
    reviewed_by: str = ""
    reviewed_on: date | None = None
    evidence: str = ""
    reopened_action_id: int | None = None


_COLUMNS = (
    "id, code, capa_action_id, status, due_on, criteria, scheduled_by,"
    " scheduled_on, reviewed_by, reviewed_on, evidence, reopened_action_id"
)


def get_check(store: Store, check_id: int) -> EffectivenessCheck:
    return records.get_record(
        store, EffectivenessCheck, "capa_effectiveness", _COLUMNS, check_id, "effectiveness check"
    )


def list_checks(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[EffectivenessCheck]:
    records.validate_status("effectiveness", status, ("scheduled", "effective", "ineffective"))
    return records.list_filtered(
        store,
        EffectivenessCheck,
        "capa_effectiveness",
        _COLUMNS,
        [("status", status)],
        "due_on, code",
        (limit, offset),
    )


def schedule_check(
    store: Store,
    *,
    actor: str,
    code: str,
    capa_action_id: int,
    due_on: str,
    criteria: str,
    scheduled_on: str,
) -> EffectivenessCheck:
    due, day = parse_date("due_on", due_on), parse_date("scheduled_on", scheduled_on)
    if due <= day:
        raise ValidationError("due_on must be after scheduled_on")
    with store.mutation(actor) as actor:
        action = get_action(store, capa_action_id)
        if action.status != "verified":
            raise BlockedError(f"CAPA {action.code} is {action.status}, not verified")
        if action.verified_on is not None and day < action.verified_on:
            raise ValidationError("scheduled_on is before the CAPA was verified")
        check_id = records.create_coded(
            store,
            actor,
            "capa_effectiveness",
            "effectiveness check",
            "capa_effectiveness",
            require_code("code", code),
            {
                "capa_action_id": capa_action_id,
                "due_on": due.isoformat(),
                "criteria": require_text("criteria", criteria, max_length=1000),
                "scheduled_by": actor,
                "scheduled_on": day.isoformat(),
            },
            audit_action="capa_effectiveness.schedule",
        )
    return get_check(store, check_id)
