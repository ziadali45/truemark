"""Supplier approval standing derived from evaluations.

A subcontractor with no evaluation yet is unrated: work may be
sent, but the standing report says so plainly. Once evaluated,
the approval row governs: suspended and rejected suppliers are
blocked from new orders, conditional suppliers carry their
conditions, and an approval past its date is expired however
good the last score was.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.errors import BlockedError, NotFoundError
from truemark.store import Store


def _supplier_code(store: Store, subcontractor_id: int) -> str:
    row = store.query_one("SELECT code FROM subcontractors WHERE id = ?", (subcontractor_id,))
    if row is None:
        raise NotFoundError(f"subcontractor not found: {subcontractor_id}")
    return str(row["code"])


class SupplierApproval(NamedTuple):
    id: int
    subcontractor_id: int
    status: str
    approved_until: date | None
    conditions: str
    updated_on: date
    updated_by: str


APPROVAL_COLUMNS = (
    "id, subcontractor_id, status, approved_until, conditions, updated_on, updated_by"
)


class SupplierStanding(NamedTuple):
    subcontractor_code: str
    subcontractor_name: str
    status: str
    approved_until: date | None
    conditions: str
    expired: bool
    evaluations: int
    last_outcome: str
    last_evaluated_on: date | None


def get_approval(store: Store, subcontractor_id: int) -> SupplierApproval | None:
    _supplier_code(store, subcontractor_id)
    rows = records.list_records(
        store,
        SupplierApproval,
        f"SELECT {APPROVAL_COLUMNS} FROM supplier_approvals WHERE subcontractor_id = ?",
        (subcontractor_id,),
    )
    return rows[0] if rows else None


def require_supplier_approved(store: Store, subcontractor_id: int, *, on: date) -> None:
    """Refuse new subcontract work to a suspended or rejected supplier."""
    approval = get_approval(store, subcontractor_id)
    if approval is None:
        return
    if approval.status in ("suspended", "rejected"):
        code = _supplier_code(store, subcontractor_id)
        raise BlockedError(f"subcontractor {code} is {approval.status} after supplier evaluation")
    if approval.approved_until is not None and on > approval.approved_until:
        code = _supplier_code(store, subcontractor_id)
        raise BlockedError(f"subcontractor {code} approval expired on {approval.approved_until}")


def supplier_standing(store: Store, *, as_of: date) -> list[SupplierStanding]:
    """Every subcontractor with approval status and evaluation history."""
    rows = store.query_all(
        "SELECT s.code AS code, s.name AS name, a.status AS status,"
        " a.approved_until AS approved_until, a.conditions AS conditions,"
        " COUNT(e.id) AS evaluations, MAX(e.evaluated_on) AS last_on"
        " FROM subcontractors s"
        " LEFT JOIN supplier_approvals a ON a.subcontractor_id = s.id"
        " LEFT JOIN supplier_evaluations e ON e.subcontractor_id = s.id"
        " GROUP BY s.id ORDER BY s.code"
    )
    standing = []
    for row in rows:
        approved_until = (
            date.fromisoformat(str(row["approved_until"])) if row["approved_until"] else None
        )
        last_on = date.fromisoformat(str(row["last_on"])) if row["last_on"] else None
        last_outcome = ""
        if last_on is not None:
            outcome_row = store.query_one(
                "SELECT e.outcome AS outcome FROM supplier_evaluations e"
                " JOIN subcontractors s ON s.id = e.subcontractor_id"
                " WHERE s.code = ? ORDER BY e.evaluated_on DESC, e.id DESC LIMIT 1",
                (row["code"],),
            )
            last_outcome = str(outcome_row["outcome"]) if outcome_row else ""
        standing.append(
            SupplierStanding(
                subcontractor_code=str(row["code"]),
                subcontractor_name=str(row["name"]),
                status=str(row["status"] or "unrated"),
                approved_until=approved_until,
                conditions=str(row["conditions"] or ""),
                expired=approved_until is not None and as_of > approved_until,
                evaluations=int(row["evaluations"]),
                last_outcome=last_outcome,
                last_evaluated_on=last_on,
            )
        )
    return standing


def evaluations_due(store: Store, *, as_of: date, within_days: int = 60) -> list[SupplierStanding]:
    """Approved suppliers whose re-evaluation falls due soon or overdue."""
    due = []
    for item in supplier_standing(store, as_of=as_of):
        if item.approved_until is None:
            continue
        if (item.approved_until - as_of).days <= within_days:
            due.append(item)
    return sorted(due, key=lambda item: (item.approved_until or as_of, item.subcontractor_code))
