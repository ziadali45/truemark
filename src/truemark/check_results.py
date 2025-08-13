"""Intermediate check results and the quarantine register.

Recording a result computes deviation and pass/fail against the
plan's acceptance limit — neither is typed in. A failure opens a
quarantine register row that job work with the standard refuses
(see standards.require_usable_standard) and that stops an asset
returning to service. Only a passing recheck by a second person
releases it; the same person's pass is recorded but leaves the
register open. Results may not predate the plan's latest result.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.check_plans import CheckPlan, target_label
from truemark.records import audit_change, get_record, insert_fields, list_records, update_fields
from truemark.store import Store

RESULT_COLUMNS = (
    "id, plan_id, performed_on, performed_by, measured, expected, deviation, outcome, note"
)
QUARANTINE_COLUMNS = (
    "id, plan_id, result_id, standard_id, asset_id, status, opened_on, opened_by, "
    "released_on, released_by, release_result_id, note"
)


class CheckResult(NamedTuple):
    id: int
    plan_id: int
    performed_on: date
    performed_by: str
    measured: Decimal
    expected: Decimal
    deviation: Decimal
    outcome: str
    note: str = ""


class Quarantine(NamedTuple):
    id: int
    plan_id: int
    result_id: int
    standard_id: int | None
    asset_id: int | None
    status: str
    opened_on: date
    opened_by: str
    released_on: date | None = None
    released_by: str = ""
    release_result_id: int | None = None
    note: str = ""


class CheckOutcome(NamedTuple):
    result: CheckResult
    quarantined: bool
    released: bool
    quarantine_id: int | None


def open_quarantine(
    store: Store, *, standard_id: int | None = None, asset_id: int | None = None
) -> Quarantine | None:
    """The open quarantine for one target, whichever plan raised it."""
    rows = list_records(
        store,
        Quarantine,
        f"SELECT {QUARANTINE_COLUMNS} FROM check_quarantines WHERE status = 'open'"
        " AND ((? IS NOT NULL AND standard_id = ?) OR (? IS NOT NULL AND asset_id = ?))"
        " ORDER BY id LIMIT 1",
        (standard_id, standard_id, asset_id, asset_id),
    )
    return rows[0] if rows else None


def _open_for_plan(store: Store, plan: CheckPlan) -> Quarantine | None:
    return open_quarantine(store, standard_id=plan.standard_id, asset_id=plan.asset_id)


def _latest_result_day(store: Store, plan_id: int) -> date | None:
    row = store.query_one(
        "SELECT MAX(performed_on) AS latest FROM check_results WHERE plan_id = ?", (plan_id,)
    )
    return date.fromisoformat(str(row["latest"])) if row is not None and row["latest"] else None


def _fail_effect(
    store: Store, plan: CheckPlan, result_id: int, actor: str, day: date, note: str
) -> CheckOutcome:
    existing = _open_for_plan(store, plan)
    if existing is not None:
        return CheckOutcome(_get_result(store, result_id), True, False, existing.id)
    quarantine_id = insert_fields(
        store,
        "check_quarantines",
        {
            "plan_id": plan.id,
            "result_id": result_id,
            "standard_id": plan.standard_id,
            "asset_id": plan.asset_id,
            "opened_on": day.isoformat(),
            "opened_by": actor,
            "note": note,
        },
    )
    detail = f"{target_label(store, plan)} quarantined after failed {plan.code} check"
    audit_change(store, actor, "check.quarantine", "check_plan", plan.id, detail)
    return CheckOutcome(_get_result(store, result_id), True, False, quarantine_id)


def _pass_effect(
    store: Store, plan: CheckPlan, result_id: int, actor: str, day: date
) -> CheckOutcome:
    existing = _open_for_plan(store, plan)
    if existing is None:
        return CheckOutcome(_get_result(store, result_id), False, False, None)
    if actor == existing.opened_by:
        return CheckOutcome(_get_result(store, result_id), True, False, existing.id)
    update_fields(
        store,
        "check_quarantines",
        existing.id,
        {
            "status": "released",
            "released_on": day.isoformat(),
            "released_by": actor,
            "release_result_id": result_id,
        },
    )
    detail = f"{target_label(store, plan)} released by second-person {plan.code} recheck"
    audit_change(store, actor, "check.release", "check_plan", plan.id, detail)
    return CheckOutcome(_get_result(store, result_id), False, True, existing.id)


def _get_result(store: Store, result_id: int) -> CheckResult:
    return get_record(
        store, CheckResult, "check_results", RESULT_COLUMNS, result_id, "check result"
    )
