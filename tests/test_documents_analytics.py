"""Document analytics: cadence, latency, portfolios, gaps."""

from helpers import ACTOR
from truemark.documents import add_revision, create_document
from truemark.documents_analytics import (
    approval_latency,
    kind_mix,
    owner_portfolio,
    revision_cadence,
    unapproved_documents,
)
from truemark.documents_approve import approve_revision
from truemark.store import Store

APPROVER = "quality-lead"


def make_doc(
    store: Store,
    code: str,
    *,
    kind: str = "procedure",
    owner: str = "sam",
    created_on: str = "2026-01-01",
) -> int:
    return create_document(
        store,
        actor=ACTOR,
        code=code,
        title=f"{code} title",
        kind=kind,
        owner=owner,
        created_on=created_on,
    ).id


def approved_doc(store: Store, code: str, *, approve_on: str = "2026-01-20") -> int:
    doc_id = make_doc(store, code)
    revision = add_revision(
        store, actor=ACTOR, document_id=doc_id, summary="first", created_on="2026-01-02"
    )
    approve_revision(store, actor=APPROVER, revision_id=revision.id, approved_on=approve_on)
    return doc_id


def test_cadence_and_latency(store: Store) -> None:
    approved_doc(store, "PROC-1")
    make_doc(store, "PROC-2", created_on="2026-01-01")
    cadence = {row.code: row for row in revision_cadence(store, as_of="2026-06-01")}
    assert cadence["PROC-1"].current_revision == 1
    assert cadence["PROC-1"].verdict == "cadence healthy"
    assert cadence["PROC-2"].verdict == "no approved revision"
    latency = approval_latency(store)
    assert latency[0].approver == APPROVER
    assert latency[0].median_days == 18.0
    assert latency[0].verdict == "ordinary latency"


def test_portfolio_kind_mix_and_unapproved(store: Store) -> None:
    approved_doc(store, "PROC-1")
    draft_only = make_doc(store, "FORM-1", kind="form")
    add_revision(
        store, actor=ACTOR, document_id=draft_only, summary="draft", created_on="2026-01-05"
    )
    portfolio = owner_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].owner == "sam"
    assert portfolio[0].active_documents == 2
    assert portfolio[0].without_approved == 1
    assert portfolio[0].verdict == "owns unapproved documents"
    mix = {row.kind: row for row in kind_mix(store)}
    assert mix["procedure"].revisions == 1
    assert mix["form"].documents == 1
    unapproved = unapproved_documents(store, as_of="2026-06-01")
    assert [row.code for row in unapproved] == ["FORM-1"]
    assert unapproved[0].verdict == "draft abandoned in place"


def test_cadence_latency_portfolio_branches(store: Store) -> None:
    approved_doc(store, "PROC-OLD", approve_on="2024-01-20")
    cadence = {row.code: row for row in revision_cadence(store, as_of="2026-06-01")}
    assert cadence["PROC-OLD"].verdict == "untouched past two intervals"
    latency = approval_latency(store)
    assert latency[0].approver == APPROVER
    portfolio = owner_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].reviews_due_90d == 1
    mix = {row.kind: row for row in kind_mix(store)}
    assert mix["procedure"].verdict == "ordinary mix"
    make_doc(store, "FORM-NEW", kind="form")
    unapproved = unapproved_documents(store, as_of="2026-06-01")
    assert unapproved[0].verdict == "created, never drafted"


def test_prompt_approver_and_pending_draft(store: Store) -> None:
    doc_id = make_doc(store, "PROC-FAST")
    revision = add_revision(
        store, actor=ACTOR, document_id=doc_id, summary="first", created_on="2026-01-02"
    )
    approve_revision(store, actor=APPROVER, revision_id=revision.id, approved_on="2026-01-05")
    latency = approval_latency(store)
    assert latency[0].verdict == "prompt approver"
    draft = make_doc(store, "FORM-PEND", kind="form")
    add_revision(store, actor=ACTOR, document_id=draft, summary="draft", created_on="2026-05-20")
    unapproved = unapproved_documents(store, as_of="2026-06-01")
    assert unapproved[0].verdict == "approval pending"
    portfolio = owner_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].verdict == "owns unapproved documents"


def test_churning_and_abandoned_draft(store: Store) -> None:
    doc_id = approved_doc(store, "PROC-CHURN", approve_on="2026-05-20")
    for day in ("2026-05-25", "2026-05-28", "2026-05-31"):
        revision = add_revision(
            store, actor=ACTOR, document_id=doc_id, summary="tweak", created_on=day
        )
        approve_revision(store, actor=APPROVER, revision_id=revision.id, approved_on=day)
    cadence = {row.code: row for row in revision_cadence(store, as_of="2026-06-01")}
    assert cadence["PROC-CHURN"].verdict == "churning"
    stale = make_doc(store, "FORM-STALE", kind="form")
    add_revision(store, actor=ACTOR, document_id=stale, summary="old", created_on="2026-01-01")
    unapproved = {row.code: row for row in unapproved_documents(store, as_of="2026-06-01")}
    assert unapproved["FORM-STALE"].verdict == "draft abandoned in place"
    mix = {row.kind: row for row in kind_mix(store)}
    assert mix["form"].verdict == "ordinary mix"


def test_forms_outnumber_and_never_revised(store: Store) -> None:
    for index in range(5):
        make_doc(store, f"FORM-{index}", kind="form")
    make_doc(store, "POL-1", kind="policy")
    mix = {row.kind: row for row in kind_mix(store)}
    assert mix["form"].verdict == "forms outnumber guidance"
    assert mix["policy"].verdict == "written, never revised"
    portfolio = owner_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].verdict == "owns unapproved documents"


def test_slow_approver_and_review_overdue(store: Store) -> None:
    doc_id = make_doc(store, "PROC-SLOW")
    revision = add_revision(
        store, actor=ACTOR, document_id=doc_id, summary="first", created_on="2025-01-02"
    )
    approve_revision(store, actor=APPROVER, revision_id=revision.id, approved_on="2025-03-01")
    latency = approval_latency(store)
    assert latency[0].verdict == "drafts wait for a diary"
    cadence = {row.code: row for row in revision_cadence(store, as_of="2026-06-01")}
    assert cadence["PROC-SLOW"].verdict in (
        "review overdue in spirit",
        "untouched past two intervals",
    )


def test_heavily_revised_kind(store: Store) -> None:
    doc_id = make_doc(store, "PROC-MANY")
    for index in range(5):
        add_revision(
            store,
            actor=ACTOR,
            document_id=doc_id,
            summary=f"rev {index}",
            created_on=f"2026-0{index + 1}-15",
        )
    mix = {row.kind: row for row in kind_mix(store)}
    assert mix["procedure"].verdict == "heavily revised kind"
    portfolio = owner_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].active_documents == 1


def test_large_portfolio_and_forgotten_draft(store: Store) -> None:
    for index in range(10):
        doc_id = make_doc(store, f"PROC-L{index}")
        revision = add_revision(
            store,
            actor=ACTOR,
            document_id=doc_id,
            summary="first",
            created_on="2026-01-02",
        )
        approve_revision(store, actor=APPROVER, revision_id=revision.id, approved_on="2026-01-05")
    portfolio = owner_portfolio(store, as_of="2026-06-01")
    assert portfolio[0].verdict == "large portfolio"
    stale = make_doc(store, "PROC-FORGOT", owner="lee")
    revision = add_revision(
        store,
        actor=ACTOR,
        document_id=stale,
        summary="first",
        created_on="2026-01-02",
    )
    approve_revision(store, actor="slow-lead", revision_id=revision.id, approved_on="2026-05-01")
    latency = {row.approver: row for row in approval_latency(store)}
    assert latency["slow-lead"].verdict == "drafts wait for a diary"
