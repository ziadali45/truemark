"""Document analytics: cadence, latency and owner portfolios.

Review-due reporting names the next deadline; analytics
judges the system behind it. Revision cadence shows which
documents churn and which have not moved in years, approval
latency separates slow authors from slow approvers, and the
owner portfolio names whose review load lands all at once.

A document revised every fortnight is not well maintained,
it is unstable; a document untouched past two review
intervals is not stable, it is forgotten. The cadence
verdict keeps those failures distinct, and unapproved
documents are aged from their oldest draft so a fresh
revision cannot reset the clock on an abandoned approval.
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


class OwnerPortfolio(NamedTuple):
    owner: str
    active_documents: int
    without_approved: int
    reviews_due_90d: int
    kinds: str
    verdict: str


def owner_portfolio(store: Store, *, as_of: str) -> list[OwnerPortfolio]:
    """Controlled documents per owner, with near reviews counted.

    Ownership spread thin is fine until every review lands
    in one quarter. The portfolio counts reviews due inside
    ninety days beside the total, so the clash is visible
    while it can still be rescheduled.
    """
    day = parse_date("as_of", as_of)
    by_owner: dict[str, list[ControlledDocument]] = {}
    for doc in list_documents(store, limit=None):
        if doc.status == "active":
            by_owner.setdefault(doc.owner, []).append(doc)
    rows: list[OwnerPortfolio] = []
    for owner, docs in by_owner.items():
        without = 0
        due_soon = 0
        for doc in docs:
            current = current_revision(store, doc.id)
            if current is None:
                without += 1
            elif current.next_review_on is not None and (current.next_review_on - day).days <= 90:
                due_soon += 1
        if without:
            verdict = "owns unapproved documents"
        elif due_soon >= 3:
            verdict = "review clash coming"
        elif len(docs) >= 10:
            verdict = "large portfolio"
        else:
            verdict = "manageable"
        rows.append(
            OwnerPortfolio(
                owner=owner,
                active_documents=len(docs),
                without_approved=without,
                reviews_due_90d=due_soon,
                kinds=", ".join(sorted({doc.kind for doc in docs})),
                verdict=verdict,
            )
        )
    rank = {"owns unapproved documents": 0, "review clash coming": 1}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 2), -row.active_documents))


class KindMix(NamedTuple):
    kind: str
    documents: int
    active: int
    revisions: int
    mean_revisions: float | None
    verdict: str


def kind_mix(store: Store) -> list[KindMix]:
    """The controlled library by document kind.

    A library heavy on forms and light on procedures records
    work it does not describe. Mean revisions per kind shows
    where the writing effort actually goes.
    """
    grouped: dict[str, list[tuple[ControlledDocument, list[DocumentRevision]]]] = {}
    for doc, revisions in _library(store):
        grouped.setdefault(doc.kind, []).append((doc, revisions))
    rows: list[KindMix] = []
    for kind, entries in sorted(grouped.items()):
        revision_count = sum(len(revisions) for _doc, revisions in entries)
        mean = round(revision_count / len(entries), 2) if entries else None
        if kind == "form" and len(entries) >= 5:
            verdict = "forms outnumber guidance"
        elif mean is not None and mean >= 5:
            verdict = "heavily revised kind"
        elif revision_count == 0:
            verdict = "written, never revised"
        else:
            verdict = "ordinary mix"
        rows.append(
            KindMix(
                kind=kind,
                documents=len(entries),
                active=sum(1 for doc, _revs in entries if doc.status == "active"),
                revisions=revision_count,
                mean_revisions=mean,
                verdict=verdict,
            )
        )
    return rows


class UnapprovedDocument(NamedTuple):
    code: str
    kind: str
    owner: str
    draft_revisions: int
    oldest_draft_on: str | None
    age_days: int | None
    verdict: str


def unapproved_documents(store: Store, *, as_of: str) -> list[UnapprovedDocument]:
    """Active documents with no approved revision to work from.

    Staff cannot follow a draft, so an active document
    without an approved revision is either new and urgent
    or abandoned in place. Age separates the two.
    """
    day = parse_date("as_of", as_of)
    rows: list[UnapprovedDocument] = []
    for doc, revisions in _library(store):
        if doc.status != "active":
            continue
        if current_revision(store, doc.id) is not None:
            continue
        drafts = [rev for rev in revisions if rev.status == "draft"]
        oldest = min((rev.created_on for rev in drafts), default=None)
        age = (day - oldest).days if oldest else None
        if not revisions:
            verdict = "created, never drafted"
        elif age is not None and age > 90:
            verdict = "draft abandoned in place"
        else:
            verdict = "approval pending"
        rows.append(
            UnapprovedDocument(
                code=doc.code,
                kind=doc.kind,
                owner=doc.owner,
                draft_revisions=len(drafts),
                oldest_draft_on=oldest.isoformat() if oldest else None,
                age_days=age,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-(row.age_days or 0), row.code))
