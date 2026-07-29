"""Document analytics: cadence, latency and owner portfolios.

Review-due reporting names the next deadline; analytics
judges the system behind it. Revision cadence shows which
documents churn and which have not moved in years, approval
latency separates slow authors from slow approvers, and the
owner portfolio names whose review load lands all at once.
"""

from itertools import pairwise
from statistics import median
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.documents import ControlledDocument, DocumentRevision, list_documents
from truemark.documents_approve import current_revision, list_revisions
from truemark.store import Store


def _library(store: Store) -> list[tuple[ControlledDocument, list[DocumentRevision]]]:
    return [(doc, list_revisions(store, doc.id)) for doc in list_documents(store, limit=None)]


class RevisionCadence(NamedTuple):
    code: str
    kind: str
    owner: str
    revisions: int
    current_revision: int | None
    median_gap_days: float | None
    days_since_current: int | None
    verdict: str


def revision_cadence(store: Store, *, as_of: str) -> list[RevisionCadence]:
    """How often each active document is revised, and how stale it is.

    A procedure revised monthly is either improving fast or
    never settled; one untouched for three review intervals
    is either perfect or forgotten, and the verdict refuses
    to assume perfect.
    """
    day = parse_date("as_of", as_of)
    rows: list[RevisionCadence] = []
    for doc, revisions in _library(store):
        if doc.status != "active":
            continue
        current = current_revision(store, doc.id)
        created = [rev.created_on for rev in revisions]
        gaps = [(later - earlier).days for earlier, later in pairwise(created)]
        since = (day - current.effective_on).days if current and current.effective_on else None
        interval_days = doc.review_interval_months * 30
        if current is None:
            verdict = "no approved revision"
        elif since is not None and since > interval_days * 2:
            verdict = "untouched past two intervals"
        elif gaps and median(gaps) < 30:
            verdict = "churning"
        elif since is not None and since > interval_days:
            verdict = "review overdue in spirit"
        else:
            verdict = "cadence healthy"
        rows.append(
            RevisionCadence(
                code=doc.code,
                kind=doc.kind,
                owner=doc.owner,
                revisions=len(revisions),
                current_revision=current.revision if current else None,
                median_gap_days=float(median(gaps)) if gaps else None,
                days_since_current=since,
                verdict=verdict,
            )
        )
    rank = {"no approved revision": 0, "untouched past two intervals": 1, "churning": 2}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 3), row.code))


class ApprovalLatency(NamedTuple):
    approver: str
    approvals: int
    median_days: float | None
    slowest_days: int | None
    authors_served: int
    verdict: str


def approval_latency(store: Store) -> list[ApprovalLatency]:
    """Draft-to-approval time per approver.

    Approval must come from someone other than the author,
    so latency is a queue with names on it. A median over a
    month means drafts wait for a diary, not a decision.
    """
    by_approver: dict[str, list[DocumentRevision]] = {}
    for _doc, revisions in _library(store):
        for rev in revisions:
            if rev.approved_by and rev.approved_on is not None:
                by_approver.setdefault(rev.approved_by, []).append(rev)
    rows: list[ApprovalLatency] = []
    for approver, revisions in by_approver.items():
        waits = [
            (rev.approved_on - rev.created_on).days
            for rev in revisions
            if rev.approved_on is not None
        ]
        median_wait = float(median(waits)) if waits else None
        if median_wait is not None and median_wait > 30:
            verdict = "drafts wait for a diary"
        elif waits and max(waits) > 90:
            verdict = "one draft forgotten"
        elif median_wait is not None and median_wait <= 7:
            verdict = "prompt approver"
        else:
            verdict = "ordinary latency"
        rows.append(
            ApprovalLatency(
                approver=approver,
                approvals=len(revisions),
                median_days=median_wait,
                slowest_days=max(waits) if waits else None,
                authors_served=len({rev.author for rev in revisions}),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-(row.median_days or 0), row.approver))
