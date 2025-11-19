"""Recall closure criteria, progress and the overdue report."""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.recall_cases import CASE_COLUMNS, RecallCase, get_case, list_parties
from truemark.store import Store
from truemark.validation import require_text


class CaseProgress(NamedTuple):
    case_code: str
    status: str
    due_on: date
    parties: int
    notified: int
    acknowledged: int
    resolved: int
    outstanding: int


def case_progress(store: Store, case_id: int) -> CaseProgress:
    case = get_case(store, case_id)
    parties = list_parties(store, case_id)
    resolved = sum(1 for party in parties if party.resolved)
    return CaseProgress(
        case_code=case.code,
        status=case.status,
        due_on=case.due_on,
        parties=len(parties),
        notified=sum(1 for party in parties if party.notified_on is not None),
        acknowledged=sum(1 for party in parties if party.acknowledged_on is not None),
        resolved=resolved,
        outstanding=len(parties) - resolved,
    )


def close_case(
    store: Store, *, actor: str, case_id: int, closed_on: str, resolution: str
) -> RecallCase:
    """Close only when every party is notified, acked and dispositioned."""
    cleaned = require_text("resolution", resolution, max_length=1000)
    day = parse_date("closed_on", closed_on)
    with store.mutation(actor) as actor:
        case = get_case(store, case_id)
        if case.status != "open":
            raise ConflictError(f"recall case {case.code} is already {case.status}")
        if day < case.opened_on:
            raise ValidationError(f"closed_on {day} is before opened_on {case.opened_on}")
        unresolved = [p for p in list_parties(store, case_id) if not p.resolved]
        if unresolved:
            names = ", ".join(f"{p.customer_code}/{p.job_code}" for p in unresolved[:5])
            raise BlockedError(
                f"recall case {case.code} has {len(unresolved)} unresolved part(y/ies): {names}"
            )
        records.update_fields(
            store,
            "recall_cases",
            case_id,
            {
                "status": "closed",
                "closed_by": actor,
                "closed_on": day.isoformat(),
                "resolution": cleaned,
            },
        )
        records.audit_change(store, actor, "recall_case.close", "recall_case", case_id, case.code)
    return get_case(store, case_id)


class OverdueCase(NamedTuple):
    case_code: str
    finding_id: int
    due_on: date
    days_overdue: int
    parties: int
    outstanding: int
    unnotified: int


def overdue_cases(store: Store, *, as_of: date) -> list[OverdueCase]:
    """Open cases past due, worst first, with what is still missing."""
    rows = records.list_records(
        store,
        RecallCase,
        f"SELECT {CASE_COLUMNS} FROM recall_cases"
        " WHERE status = 'open' AND due_on < ? ORDER BY due_on, code",
        (as_of.isoformat(),),
    )
    overdue = []
    for case in rows:
        parties = list_parties(store, case.id)
        overdue.append(
            OverdueCase(
                case_code=case.code,
                finding_id=case.finding_id,
                due_on=case.due_on,
                days_overdue=(as_of - case.due_on).days,
                parties=len(parties),
                outstanding=sum(1 for p in parties if not p.resolved),
                unnotified=sum(1 for p in parties if p.notified_on is None),
            )
        )
    return overdue


class CustomerRecall(NamedTuple):
    customer_code: str
    open_cases: int
    parties: int
    outstanding: int
    unnotified: int


def customer_summary(store: Store) -> list[CustomerRecall]:
    """Open recall exposure per customer, most outstanding first."""
    rows = store.query_all(
        "SELECT p.customer_code, COUNT(DISTINCT p.case_id) AS open_cases,"
        " COUNT(*) AS parties,"
        " SUM(CASE WHEN p.notified_on IS NULL OR p.acknowledged_on IS NULL"
        "   OR p.return_status NOT IN ('recalibrated', 'waived', 'not_required')"
        "   THEN 1 ELSE 0 END) AS outstanding,"
        " SUM(CASE WHEN p.notified_on IS NULL THEN 1 ELSE 0 END) AS unnotified"
        " FROM recall_parties p JOIN recall_cases c ON c.id = p.case_id"
        " WHERE c.status = 'open'"
        " GROUP BY p.customer_code ORDER BY outstanding DESC, p.customer_code"
    )
    return [records.from_row(CustomerRecall, row) for row in rows]
