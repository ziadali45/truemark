"""Audit programme coverage, completion and finding ageing."""

from helpers import ACTOR
from truemark.audit_findings import raise_finding
from truemark.audit_programme import (
    branch_coverage,
    clause_coverage,
    finding_ageing,
    programme_completion,
)
from truemark.audits import create_audit, start_audit
from truemark.branches import create_branch
from truemark.store import Store


def _audit(store: Store, code: str, branch_id: int | None, planned: str) -> int:
    audit = create_audit(
        store,
        actor=ACTOR,
        code=code,
        title=f"Audit {code}",
        scope="QMS",
        lead_auditor="qm",
        planned_on=planned,
        branch_id=branch_id,
    )
    return audit.id


def test_programme_completion_and_coverage(store: Store) -> None:
    north = create_branch(store, actor=ACTOR, code="NORTH", name="North lab")
    first = _audit(store, "IA-N1", north.id, "2026-03-01")
    _audit(store, "IA-N2", north.id, "2026-09-01")
    _audit(store, "IA-X1", None, "2026-05-01")
    start_audit(store, actor=ACTOR, audit_id=first, started_on="2026-03-02")
    raise_finding(
        store,
        actor=ACTOR,
        audit_id=first,
        code="F-N1",
        severity="major",
        description="Missing records",
        raised_on="2026-03-03",
        clause="7.5",
    )
    raise_finding(
        store,
        actor=ACTOR,
        audit_id=first,
        code="F-N2",
        severity="minor",
        description="Label wear",
        raised_on="2026-03-03",
        clause="7.5",
    )
    completion = programme_completion(store, year=2026)
    assert completion["planned"] == 3
    assert completion["completed"] == 0
    assert completion["completion_percent"] == 0.0
    coverage = {row.branch_code: row for row in branch_coverage(store, year=2026)}
    assert coverage["NORTH"].audits_planned == 2
    assert coverage["NORTH"].findings_raised == 2
    assert coverage["UNSCOPED"].audits_planned == 1
    clauses = clause_coverage(store, year=2026)
    assert len(clauses) == 1
    assert clauses[0].clause == "7.5"
    assert clauses[0].findings == 2
    assert clauses[0].major_findings == 1
    assert clauses[0].open_findings == 2
    assert programme_completion(store, year=2025)["planned"] == 0


def test_finding_ageing_buckets(store: Store) -> None:
    audit_id = _audit(store, "IA-A1", None, "2026-01-10")
    start_audit(store, actor=ACTOR, audit_id=audit_id, started_on="2026-01-11")
    raise_finding(
        store,
        actor=ACTOR,
        audit_id=audit_id,
        code="F-OLD",
        severity="minor",
        description="Old",
        raised_on="2026-01-12",
    )
    raise_finding(
        store,
        actor=ACTOR,
        audit_id=audit_id,
        code="F-NEW",
        severity="observation",
        description="New",
        raised_on="2026-12-01",
    )
    ageing = finding_ageing(store, as_of="2026-12-25")
    assert [row.code for row in ageing] == ["F-OLD", "F-NEW"]
    assert ageing[0].bucket == "over-180"
    assert ageing[0].age_days == 347
    assert ageing[1].bucket == "0-30"
    complete = programme_completion(store, year=2026)
    assert complete["cancelled"] == 0
