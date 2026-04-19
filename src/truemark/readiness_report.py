"""Register-level readiness reporting across assessment visits.

One checklist answers "are we ready for this visit"; the
register answers the management questions behind it: which
open checklists are already past their audit date with
required evidence still pending, which owners carry the most
unfinished preparation, and which evidence category keeps
blocking readiness across visits. A category that blocks
twice is a system problem, not a diary problem, and this
report is where that pattern becomes visible before the
assessor finds it.
"""

from datetime import date
from typing import NamedTuple

from truemark import readiness
from truemark.dates import parse_date
from truemark.store import Store


class OverdueReadiness(NamedTuple):
    readiness_id: int
    code: str
    accrediting_body: str
    owner: str
    audit_on: date
    days_overdue: int
    pending_required: int
    score_pct: int


class ReadinessSummary(NamedTuple):
    as_of: date
    open_checklists: int
    ready_checklists: int
    cancelled_checklists: int
    overdue_open: int
    fully_ready_open: int
    pending_required_items: int


class OwnerReadiness(NamedTuple):
    owner: str
    open_checklists: int
    pending_required: int
    next_audit_on: date | None


class CategoryBlockers(NamedTuple):
    category: str
    pending_required: int
    checklists_blocked: int


def overdue_readiness(store: Store, *, as_of: str) -> list[OverdueReadiness]:
    """Open checklists whose audit date has passed, most overdue first."""
    on = parse_date("as_of", as_of)
    overdue: list[OverdueReadiness] = []
    for checklist in readiness.list_readiness(store, status="open"):
        if checklist.audit_on >= on:
            continue
        score = readiness.readiness_score(store, checklist.id)
        overdue.append(
            OverdueReadiness(
                readiness_id=checklist.id,
                code=checklist.code,
                accrediting_body=checklist.accrediting_body,
                owner=checklist.owner,
                audit_on=checklist.audit_on,
                days_overdue=(on - checklist.audit_on).days,
                pending_required=score.pending_required,
                score_pct=score.score_pct,
            )
        )
    return sorted(overdue, key=lambda row: (-row.days_overdue, row.code))


def readiness_summary(store: Store, *, as_of: str) -> ReadinessSummary:
    """Checklist totals by status, with overdue and ready-to-close counts."""
    on = parse_date("as_of", as_of)
    checklists = readiness.list_readiness(store)
    open_rows = [row for row in checklists if row.status == "open"]
    scores = [readiness.readiness_score(store, row.id) for row in open_rows]
    return ReadinessSummary(
        as_of=on,
        open_checklists=len(open_rows),
        ready_checklists=sum(1 for row in checklists if row.status == "ready"),
        cancelled_checklists=sum(1 for row in checklists if row.status == "cancelled"),
        overdue_open=sum(1 for row in open_rows if row.audit_on < on),
        fully_ready_open=sum(1 for score in scores if score.pending_required == 0),
        pending_required_items=sum(score.pending_required for score in scores),
    )


def owner_workload(store: Store) -> list[OwnerReadiness]:
    """Open preparation load by owner, most pending evidence first."""
    by_owner: dict[str, list[readiness.Readiness]] = {}
    for checklist in readiness.list_readiness(store, status="open"):
        by_owner.setdefault(checklist.owner, []).append(checklist)
    rows: list[OwnerReadiness] = []
    for owner, owned in by_owner.items():
        pending = sum(readiness.readiness_score(store, row.id).pending_required for row in owned)
        rows.append(
            OwnerReadiness(
                owner=owner,
                open_checklists=len(owned),
                pending_required=pending,
                next_audit_on=min(row.audit_on for row in owned),
            )
        )
    return sorted(rows, key=lambda row: (-row.pending_required, row.owner))


def category_blockers(store: Store) -> list[CategoryBlockers]:
    """Pending required items by evidence category across open checklists."""
    pending: dict[str, int] = {}
    blocked: dict[str, set[int]] = {}
    for checklist in readiness.list_readiness(store, status="open"):
        for item in readiness.blockers(store, checklist.id):
            pending[item.category] = pending.get(item.category, 0) + 1
            blocked.setdefault(item.category, set()).add(checklist.id)
    rows = [
        CategoryBlockers(
            category=category,
            pending_required=count,
            checklists_blocked=len(blocked[category]),
        )
        for category, count in pending.items()
    ]
    return sorted(rows, key=lambda row: (-row.pending_required, row.category))
