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

from truemark.check_plans import CheckPlan, get_plan, target_label
from truemark.dates import parse_date
from truemark.errors import ConflictError, ValidationError
from truemark.records import (
    audit_change,
    get_record,
    insert_fields,
    list_filtered,
    list_records,
    update_fields,
    validate_status,
)
from truemark.store import Store
from truemark.validation import decimal_text, optional_choice, optional_text, parse_decimal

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


def record_result(
    store: Store,
    *,
    actor: str,
    plan_id: int,
    performed_on: str,
    measured: str,
    expected: str,
    note: str | None = None,
) -> CheckOutcome:
    """Record one check; deviation, outcome and quarantine are computed.

    The measured and expected values are exact decimals in the
    plan's unit. A deviation exactly on the acceptance limit still
    passes, matching the simple-acceptance rule used elsewhere for
    arrival condition; anything beyond it fails and quarantines.
    The outcome reports whether the target is quarantined after
    this result and whether this result released a quarantine, so
    callers never have to re-query the register to know the state.
    """
    day = parse_date("performed_on", performed_on)
    measured_value = parse_decimal("measured", measured)
    expected_value = parse_decimal("expected", expected)
    note_text = optional_text("note", note)
    with store.mutation(actor) as actor:
        plan = get_plan(store, plan_id)
        if not plan.active:
            raise ConflictError(f"check plan {plan.code} is retired")
        if day < plan.starts_on:
            raise ValidationError(f"performed_on {day} is before plan start {plan.starts_on}")
        latest = _latest_result_day(store, plan_id)
        if latest is not None and day < latest:
            raise ValidationError(f"performed_on {day} predates latest result {latest}")
        deviation = measured_value - expected_value
        outcome = "pass" if abs(deviation) <= plan.acceptance_limit else "fail"
        result_id = insert_fields(
            store,
            "check_results",
            {
                "plan_id": plan_id,
                "performed_on": day.isoformat(),
                "performed_by": actor,
                "measured": decimal_text(measured_value),
                "expected": decimal_text(expected_value),
                "deviation": decimal_text(deviation),
                "outcome": outcome,
                "note": note_text,
            },
        )
        detail = f"{plan.code}:{outcome}:deviation {deviation} {plan.unit}"
        audit_change(store, actor, "check.record", "check_plan", plan_id, detail)
        if outcome == "fail":
            return _fail_effect(store, plan, result_id, actor, day, note_text)
        return _pass_effect(store, plan, result_id, actor, day)


def list_results(
    store: Store,
    plan_id: int,
    *,
    outcome: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[CheckResult]:
    """Results for one plan, oldest first so drift reads left to right."""
    get_plan(store, plan_id)
    checked = optional_choice("outcome", outcome, ("pass", "fail"))
    filters = [("plan_id", plan_id), ("outcome", checked)]
    cols = RESULT_COLUMNS
    return list_filtered(
        store, CheckResult, "check_results", cols, filters, "performed_on, id", page=(limit, offset)
    )


def last_pass_on(store: Store, plan_id: int) -> date | None:
    """Most recent passing day for a plan, the due-date anchor."""
    row = store.query_one(
        "SELECT MAX(performed_on) AS latest FROM check_results"
        " WHERE plan_id = ? AND outcome = 'pass'",
        (plan_id,),
    )
    latest_pass = row["latest"] if row is not None else None
    return date.fromisoformat(str(latest_pass)) if latest_pass else None


def list_quarantines(
    store: Store,
    *,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Quarantine]:
    """The quarantine register in opening order.

    Released rows stay in the register as the evidence that a
    second person rechecked the target back into tolerance; they
    are never deleted, so an auditor can replay every episode.
    """
    validate_status("quarantine", status, ("open", "released"))
    filters = [("status", status)]
    cols = QUARANTINE_COLUMNS
    return list_filtered(
        store, Quarantine, "check_quarantines", cols, filters, "opened_on, id", page=(limit, offset)
    )


def is_quarantined(
    store: Store, *, standard_id: int | None = None, asset_id: int | None = None
) -> bool:
    """Whether either target kind currently sits in quarantine."""
    return open_quarantine(store, standard_id=standard_id, asset_id=asset_id) is not None
