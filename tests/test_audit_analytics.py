"""Audit analytics: pace, auditors, evidence, scopes, ageing."""

from helpers import ACTOR, make_audit, make_finding
from truemark.audit_analytics import (
    auditor_load,
    closure_pace,
    evidence_quality,
    finding_ageing_buckets,
    scope_load,
)
from truemark.audit_findings import close_finding, raise_finding
from truemark.audits import complete_audit
from truemark.store import Store


def test_closure_pace_and_evidence_quality(store: Store) -> None:
    audit = make_audit(store, started=True)
    major = make_finding(store, audit.id, code="F-MAJ", severity="major", raised_on="2026-01-05")
    minor = raise_finding(
        store,
        actor=ACTOR,
        audit_id=audit.id,
        code="F-MIN",
        severity="minor",
        description="Label missing",
        raised_on="2026-01-05",
        clause="7.5",
        evidence="Bench photo 12",
    )
    close_finding(
        store, actor=ACTOR, finding_id=minor.id, closed_on="2026-01-25", closure_note="Fixed"
    )
    pace = {row.severity: row for row in closure_pace(store, as_of="2026-12-01")}
    assert pace["major"].verdict == "major findings ageing"
    assert pace["minor"].median_close_days == 20.0
    assert major.status == "open"
    quality = {row.severity: row for row in evidence_quality(store)}
    assert quality["major"].verdict == "majors without evidence"
    assert quality["minor"].complete_pct == 100.0


def test_auditor_scope_and_ageing(store: Store) -> None:
    audit = make_audit(store, planned_on="2026-01-01", started=True)
    make_finding(store, audit.id, code="F-1", raised_on="2026-01-05")
    complete_audit(
        store, actor=ACTOR, audit_id=audit.id, completed_on="2026-01-10", conclusion="Sound"
    )
    load = auditor_load(store)
    assert load[0].lead_auditor == "qm"
    assert load[0].findings == 1
    assert load[0].completed == 1
    scopes = scope_load(store, as_of="2026-06-01")
    assert scopes[0].scope == "QMS"
    assert scopes[0].last_completed_on == "2026-01-10"
    buckets = finding_ageing_buckets(store, as_of="2026-12-01")
    assert buckets[-1].bucket == "over 180 days"
    assert buckets[-1].open_findings == 1
    assert buckets[-1].verdict == "closure system stalled"


def test_pace_evidence_scope_band_branches(store: Store) -> None:
    audit = make_audit(store, started=True)
    major = make_finding(store, audit.id, code="F-A", severity="major", raised_on="2026-01-05")
    minor = make_finding(store, audit.id, code="F-B", raised_on="2026-01-05")
    make_finding(store, audit.id, code="F-C", raised_on="2026-01-05")
    close_finding(
        store,
        actor=ACTOR,
        finding_id=major.id,
        closed_on="2026-02-01",
        closure_note="Fixed",
    )
    close_finding(
        store,
        actor=ACTOR,
        finding_id=minor.id,
        closed_on="2026-02-02",
        closure_note="Fixed",
    )
    pace = {row.severity: row for row in closure_pace(store, as_of="2026-03-01")}
    assert pace["major"].verdict == "closing steadily"
    assert pace["minor"].verdict == "closing steadily"
    evidence = {row.severity: row for row in evidence_quality(store)}
    assert evidence["minor"].verdict == "paperwork mostly missing"
    auditors = auditor_load(store)
    assert auditors[0].verdict == "audits never complete"
    buckets = finding_ageing_buckets(store, as_of="2026-03-01")
    assert sum(bucket.open_findings for bucket in buckets) == 1


def test_nothing_closed_and_majors_dominate(store: Store) -> None:
    audit = make_audit(store, started=True)
    make_finding(store, audit.id, code="F-M1", severity="major", raised_on="2026-01-05")
    make_finding(store, audit.id, code="F-M2", severity="major", raised_on="2026-01-06")
    make_finding(store, audit.id, code="F-m1", raised_on="2026-01-07")
    pace = {row.severity: row for row in closure_pace(store, as_of="2026-03-01")}
    assert pace["major"].verdict == "nothing closed yet"
    auditors = auditor_load(store)
    assert auditors[0].verdict == "majors dominate findings"
    scope = scope_load(store, as_of="2026-03-01")
    assert scope[0].verdict == "never completed"
    buckets = finding_ageing_buckets(store, as_of="2027-01-01")
    assert buckets[-1].verdict == "ancient majors open"


def test_backlog_growing_and_stale_scope(store: Store) -> None:
    audit = make_audit(store, planned_on="2026-01-01", started=True)
    for index in range(3):
        make_finding(store, audit.id, code=f"F-B{index}", raised_on="2026-01-05")
    closed = make_finding(store, audit.id, code="F-B9", raised_on="2026-01-05")
    close_finding(
        store,
        actor=ACTOR,
        finding_id=closed.id,
        closed_on="2026-02-01",
        closure_note="Fixed",
    )
    pace = {row.severity: row for row in closure_pace(store, as_of="2026-03-01")}
    assert pace["minor"].verdict == "backlog growing"
    complete_audit(
        store,
        actor=ACTOR,
        audit_id=audit.id,
        completed_on="2026-02-10",
        conclusion="Sound",
    )
    scope = scope_load(store, as_of="2027-06-01")
    assert scope[0].verdict == "stale coverage"


def test_never_finds_major_and_evidence_gaps(store: Store) -> None:
    for index in range(3):
        audit = make_audit(store, code=f"IA-{index}", planned_on="2026-01-01", started=True)
        raise_finding(
            store,
            actor=ACTOR,
            audit_id=audit.id,
            code=f"F-G{index}",
            severity="minor",
            description="Label missing",
            raised_on="2026-01-05",
            clause="7.5",
            evidence="Photo" if index else "",
        )
        complete_audit(
            store,
            actor=ACTOR,
            audit_id=audit.id,
            completed_on="2026-01-10",
            conclusion="Sound",
        )
    auditors = auditor_load(store)
    assert auditors[0].verdict == "never finds a major"
    evidence = {row.severity: row for row in evidence_quality(store)}
    assert evidence["minor"].verdict == "gaps to close"
    scope = scope_load(store, as_of="2026-06-01")
    assert scope[0].verdict == "ordinary attention"
