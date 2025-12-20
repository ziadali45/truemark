"""Subcontractor audit scheduling driven by evaluation risk.

An audit plan is due sooner the worse the latest supplier
evaluation went: an approved laboratory is audited on a two-year
cycle, a conditional one yearly, and a suspended or rejected one
within months, because sending work out is only defensible while
the external laboratory itself is being watched. A subcontractor
with no evaluation yet is unrated and planned on the yearly
cycle. The band and interval are frozen on the plan, so a later
evaluation never silently moves an audit that is already due.

The intervals mirror the evaluation cadence itself. An approved
laboratory is re-evaluated yearly and audited every second
cycle, which keeps the on-site visit proportionate to a clean
record. A conditional laboratory has open conditions, so the
visit lands inside the same year those conditions run. A
suspended laboratory may not receive new work at all; the
six-month audit is the route back, checking corrective action
where it happened rather than on paper. A rejected laboratory
is audited within a quarter only if the relationship is being
rebuilt, and cancelling that plan with a recorded reason is
the honest alternative when it is not.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import add_months, parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.subcontract import get_subcontractor
from truemark.validation import require_choice, require_code, require_text

STATUSES = ("planned", "scheduled", "completed", "cancelled")
OUTCOMES = ("pass", "conditional", "fail")
OPEN_STATUSES = ("planned", "scheduled")

# outcome -> (risk band, months until the audit falls due). The
# unrated case (no evaluation) shares the conditional cycle: no
# evidence is not good evidence.
_RISK: dict[str, tuple[str, int]] = {
    "approved": ("low", 24),
    "conditional": ("medium", 12),
    "suspended": ("high", 6),
    "rejected": ("critical", 3),
    "unrated": ("medium", 12),
}


class SubcontractorAudit(NamedTuple):
    id: int
    code: str
    subcontractor_id: int
    evaluation_id: int | None
    risk_band: str
    interval_months: int
    planned_on: date
    due_on: date
    scheduled_on: date | None
    auditor: str
    status: str
    completed_on: date | None
    outcome: str
    findings: str
    reschedule_count: int
    last_reason: str


COLUMNS = (
    "id, code, subcontractor_id, evaluation_id, risk_band, interval_months, "
    "planned_on, due_on, scheduled_on, auditor, status, completed_on, outcome, "
    "findings, reschedule_count, last_reason"
)


def risk_for_outcome(outcome: str) -> tuple[str, int]:
    """Risk band and audit interval in months for an outcome."""
    return _RISK[outcome]


def _latest_evaluation(store: Store, subcontractor_id: int) -> tuple[int, str, date] | None:
    row = store.query_one(
        "SELECT id, outcome, evaluated_on FROM supplier_evaluations"
        " WHERE subcontractor_id = ? ORDER BY evaluated_on DESC, id DESC LIMIT 1",
        (subcontractor_id,),
    )
    if row is None:
        return None
    return int(row["id"]), str(row["outcome"]), date.fromisoformat(str(row["evaluated_on"]))


def plan_audit(
    store: Store, *, actor: str, code: str, subcontractor_id: int, planned_on: str
) -> SubcontractorAudit:
    """Plan one audit; the due date follows the latest evaluation.

    The interval runs from the evaluation date when one exists, so
    a laboratory evaluated eleven months ago on the yearly cycle
    is due next month, not a year after somebody plans the audit.
    One open audit per subcontractor: a second plan would let the
    overdue one be forgotten behind the newer date.
    """
    cleaned = require_code("code", code)
    planned = parse_date("planned_on", planned_on)
    with store.mutation(actor) as actor:
        subcontractor = get_subcontractor(store, subcontractor_id)
        if not subcontractor.active:
            raise BlockedError(f"subcontractor {subcontractor.code} is inactive")
        open_row = store.query_one(
            "SELECT code FROM subcontractor_audits"
            " WHERE subcontractor_id = ? AND status IN ('planned', 'scheduled')",
            (subcontractor_id,),
        )
        if open_row is not None:
            raise BlockedError(
                f"subcontractor {subcontractor.code} already has open audit {open_row['code']}"
            )
        latest = _latest_evaluation(store, subcontractor_id)
        if latest is None:
            evaluation_id, band, months, basis = None, *_RISK["unrated"], planned
        else:
            evaluation_id, outcome, evaluated_on = latest
            band, months = _RISK[outcome]
            basis = evaluated_on
        audit_id = records.create_coded(
            store,
            actor,
            "subcontractor_audits",
            "subcontractor audit",
            "subcontractor_audit",
            cleaned,
            {
                "subcontractor_id": subcontractor_id,
                "evaluation_id": evaluation_id,
                "risk_band": band,
                "interval_months": months,
                "planned_on": planned.isoformat(),
                "due_on": add_months(basis, months).isoformat(),
            },
        )
    return get_audit(store, audit_id)


def get_audit(store: Store, audit_id: int) -> SubcontractorAudit:
    return records.get_record(
        store, SubcontractorAudit, "subcontractor_audits", COLUMNS, audit_id, "subcontractor audit"
    )


def list_audits(
    store: Store,
    *,
    subcontractor_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[SubcontractorAudit]:
    records.validate_status("subcontractor audit", status, STATUSES)
    if subcontractor_id is not None:
        get_subcontractor(store, subcontractor_id)
    where, params = records.where_clause(
        [("subcontractor_id", subcontractor_id), ("status", status)]
    )
    # Soonest due first: the list is a work queue, not a register.
    sql = f"SELECT {COLUMNS} FROM subcontractor_audits{where} ORDER BY due_on, code"
    return records.list_page(store, SubcontractorAudit, sql, params, limit=limit, offset=offset)


def _audit(store: Store, actor: str, verb: str, audit: SubcontractorAudit, detail: str) -> None:
    records.audit_change(
        store, actor, f"subcontractor_audit.{verb}", "subcontractor_audit", audit.id, detail
    )


def _require_open(audit: SubcontractorAudit) -> None:
    if audit.status not in OPEN_STATUSES:
        raise BlockedError(f"subcontractor audit {audit.code} is {audit.status}, not open")


def _visit_date(audit: SubcontractorAudit, scheduled_on: str) -> date:
    visit = parse_date("scheduled_on", scheduled_on)
    if visit < audit.planned_on:
        raise ValidationError("scheduled_on must not be before planned_on")
    return visit


def _set_visit(
    store: Store, audit: SubcontractorAudit, visit: date, extra: dict[str, object]
) -> None:
    fields: dict[str, object] = {"status": "scheduled", "scheduled_on": visit.isoformat()}
    records.update_fields(store, "subcontractor_audits", audit.id, {**fields, **extra})


def schedule_audit(
    store: Store, *, actor: str, audit_id: int, scheduled_on: str, auditor: str
) -> SubcontractorAudit:
    """Fix the visit date and auditor on a planned audit.

    Scheduling after the due date is allowed — the audit is then
    visibly late rather than impossible — but a date before the
    plan existed is a data error, not a schedule.
    """
    named = require_text("auditor", auditor)
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        records.require_status("subcontractor audit", audit.code, audit.status, "planned")
        _set_visit(store, audit, _visit_date(audit, scheduled_on), {"auditor": named})
        _audit(store, actor, "schedule", audit, audit.code)
    return get_audit(store, audit_id)


def reschedule_audit(
    store: Store, *, actor: str, audit_id: int, scheduled_on: str, reason: str
) -> SubcontractorAudit:
    """Move an open audit's visit, keeping count and reason.

    The due date never moves with the visit: rescheduling is how
    an audit becomes overdue, and the queue must keep saying so.
    """
    why = require_text("reason", reason)
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        _require_open(audit)
        visit = _visit_date(audit, scheduled_on)
        if visit == audit.scheduled_on:
            raise ValidationError(f"audit {audit.code} is already scheduled on {visit}")
        moved = {"reschedule_count": audit.reschedule_count + 1, "last_reason": why}
        _set_visit(store, audit, visit, moved)
        _audit(store, actor, "reschedule", audit, f"{audit.code}: {why}")
    return get_audit(store, audit_id)


def complete_audit(
    store: Store,
    *,
    actor: str,
    audit_id: int,
    completed_on: str,
    outcome: str,
    findings: str,
) -> SubcontractorAudit:
    """Close a scheduled audit with an outcome and findings.

    Only a scheduled visit can complete: completing a merely
    planned audit would record an outcome for a visit nobody
    fixed a date or auditor for. Findings are required even on a
    pass, so the record says what was actually looked at.
    """
    require_choice("outcome", outcome, OUTCOMES)
    note = require_text("findings", findings, max_length=1000)
    done = parse_date("completed_on", completed_on)
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        records.require_status("subcontractor audit", audit.code, audit.status, "scheduled")
        if audit.scheduled_on is not None and done < audit.scheduled_on:
            raise ValidationError("completed_on must not be before scheduled_on")
        records.update_fields(
            store,
            "subcontractor_audits",
            audit_id,
            {
                "status": "completed",
                "completed_on": done.isoformat(),
                "outcome": outcome,
                "findings": note,
            },
        )
        _audit(store, actor, "complete", audit, f"{audit.code}: {outcome}")
    return get_audit(store, audit_id)


def cancel_audit(store: Store, *, actor: str, audit_id: int, reason: str) -> SubcontractorAudit:
    """Cancel an open audit, recording why it will not happen.

    Cancellation frees the subcontractor for a fresh plan; the
    cancelled row stays as evidence that an audit was owed and
    deliberately not done, with the reason attached.
    """
    why = require_text("reason", reason)
    with store.mutation(actor) as actor:
        audit = get_audit(store, audit_id)
        _require_open(audit)
        records.update_fields(
            store,
            "subcontractor_audits",
            audit_id,
            {"status": "cancelled", "last_reason": why},
        )
        _audit(store, actor, "cancel", audit, f"{audit.code}: {why}")
    return get_audit(store, audit_id)


def overdue_audits(store: Store, *, as_of: str) -> list[SubcontractorAudit]:
    """Open audits past their risk-based due date, most overdue first.

    A scheduled visit after the due date stays in the queue until
    it completes: booking a late visit does not cure the lateness,
    it only bounds it.
    """
    day = parse_date("as_of", as_of)
    return records.list_records(
        store,
        SubcontractorAudit,
        f"SELECT {COLUMNS} FROM subcontractor_audits"
        " WHERE status IN ('planned', 'scheduled') AND due_on < ?"
        " ORDER BY due_on, code",
        (day.isoformat(),),
    )
