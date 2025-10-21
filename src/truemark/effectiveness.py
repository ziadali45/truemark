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
from truemark.audit_findings import get_finding
from truemark.capa_actions import create_action, get_action
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code, require_text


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


def review_check(
    store: Store,
    *,
    actor: str,
    check_id: int,
    verdict: str,
    reviewed_on: str,
    evidence: str = "",
    reopen_code: str = "",
    reopen_owner: str = "",
    reopen_due_on: str = "",
) -> EffectivenessCheck:
    """Record the verdict; ineffective reopens as a new CAPA action."""
    outcome = require_choice("verdict", verdict, ("effective", "ineffective"))
    day = parse_date("reviewed_on", reviewed_on)
    with store.mutation(actor) as actor:
        check = get_check(store, check_id)
        records.require_status("effectiveness check", check.code, check.status, "scheduled")
        action = get_action(store, check.capa_action_id)
        if actor == action.owner:
            raise BlockedError("effectiveness review must not be by the CAPA owner")
        if day < check.scheduled_on:
            raise ValidationError("reviewed_on is before scheduled_on")
        reopened_id: int | None = None
        if outcome == "ineffective":
            if not (reopen_code and reopen_owner and reopen_due_on):
                raise ValidationError(
                    "ineffective verdict needs reopen_code, reopen_owner and reopen_due_on"
                )
            if action.finding_id is not None:
                finding = get_finding(store, action.finding_id)
                if finding.status == "closed":
                    records.update_fields(store, "audit_findings", finding.id, {"status": "open"})
                    records.audit_change(
                        store,
                        actor,
                        "audit_finding.reopen",
                        "audit_finding",
                        finding.id,
                        finding.code,
                    )
            reopened = create_action(
                store,
                actor=actor,
                code=reopen_code,
                kind="corrective",
                description=f"Reopened: {action.description} (effectiveness {check.code} failed)",
                owner=reopen_owner,
                due_on=reopen_due_on,
                finding_id=action.finding_id,
                nonconformance_id=action.nonconformance_id,
            )
            reopened_id = reopened.id
        records.update_fields(
            store,
            "capa_effectiveness",
            check_id,
            {
                "status": outcome,
                "reviewed_by": actor,
                "reviewed_on": day.isoformat(),
                "evidence": optional_text("evidence", evidence, max_length=1000),
                "reopened_action_id": reopened_id,
            },
        )
        records.audit_change(
            store,
            actor,
            f"capa_effectiveness.{outcome}",
            "capa_effectiveness",
            check_id,
            check.code,
        )
    return get_check(store, check_id)


class OverdueCheck(NamedTuple):
    id: int
    code: str
    capa_code: str
    owner: str
    due_on: date
    days_overdue: int
    criteria: str


def overdue_checks(store: Store, *, as_of: str) -> list[OverdueCheck]:
    """Scheduled effectiveness checks past their due date."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT e.id, e.code, a.code AS capa_code, a.owner, e.due_on, e.criteria"
        " FROM capa_effectiveness e JOIN capa_actions a ON a.id = e.capa_action_id"
        " WHERE e.status = 'scheduled' AND e.due_on < ? ORDER BY e.due_on, e.id",
        (day.isoformat(),),
    )
    return [
        OverdueCheck(
            id=int(row["id"]),
            code=str(row["code"]),
            capa_code=str(row["capa_code"]),
            owner=str(row["owner"]),
            due_on=date.fromisoformat(str(row["due_on"])),
            days_overdue=(day - date.fromisoformat(str(row["due_on"]))).days,
            criteria=str(row["criteria"]),
        )
        for row in rows
    ]
