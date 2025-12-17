"""Subcontractor audit scheduling driven by evaluation risk.

An audit plan is due sooner the worse the latest supplier
evaluation went: an approved laboratory is audited on a two-year
cycle, a conditional one yearly, and a suspended or rejected one
within months, because sending work out is only defensible while
the external laboratory itself is being watched. A subcontractor
with no evaluation yet is unrated and planned on the yearly
cycle. The band and interval are frozen on the plan, so a later
evaluation never silently moves an audit that is already due.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import add_months, parse_date
from truemark.errors import BlockedError
from truemark.store import Store
from truemark.subcontract import get_subcontractor
from truemark.validation import require_code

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
