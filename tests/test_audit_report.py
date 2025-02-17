"""Audit programme reporting: overdue CAPA, summaries, upcoming audits."""

import pytest

from helpers import ACTOR
from truemark.audit_findings import raise_finding
from truemark.audit_report import audit_summary, overdue_capa, upcoming_audits
from truemark.audits import create_audit, list_audits, start_audit
from truemark.capa_actions import create_action
from truemark.errors import ValidationError
from truemark.store import Store


def test_overdue_capa_and_summary(store: Store) -> None:
    audit = create_audit(
        store,
        actor=ACTOR,
        code="IA-SPOT",
        title="Spot audit",
        scope="Document control",
        lead_auditor="qm",
        planned_on="2026-11-15",
    )
    start_audit(store, actor=ACTOR, audit_id=audit.id, started_on="2026-11-16")
    finding = raise_finding(
        store,
        actor=ACTOR,
        audit_id=audit.id,
        code="F-SPOT",
        severity="observation",
        description="Consider barcode scanners",
        raised_on="2026-11-17",
    )
    create_action(
        store,
        actor=ACTOR,
        code="CAPA-SPOT",
        kind="preventive",
        description="Evaluate scanners",
        owner="lee",
        due_on="2026-12-10",
        finding_id=finding.id,
    )
    overdue = overdue_capa(store, as_of="2026-12-25")
    assert len(overdue) == 1
    assert overdue[0].days_overdue == 15
    assert overdue[0].finding_code == "F-SPOT"
    summary = audit_summary(store, audit.id, as_of="2026-12-25")
    assert (summary.findings, summary.open_findings, summary.capa_overdue) == (1, 1, 1)
    assert summary.major_findings == 0
    assert summary.audit_code == "IA-SPOT"


def test_upcoming_audits_and_validation(store: Store) -> None:
    create_audit(
        store,
        actor=ACTOR,
        code="IA-2027-1",
        title="Next year",
        scope="QMS",
        lead_auditor="qm",
        planned_on="2027-02-01",
    )
    upcoming = upcoming_audits(store, as_of="2026-12-25", within_days=60)
    assert [a.code for a in upcoming] == ["IA-2027-1"]
    assert upcoming[0].days_until == 38
    assert upcoming_audits(store, as_of="2026-12-25", within_days=10) == []
    with pytest.raises(ValidationError):
        create_action(
            store,
            actor=ACTOR,
            code="CAPA-X",
            kind="reactive",
            description="x",
            owner="sam",
            due_on="2027-01-01",
        )
    with pytest.raises(ValidationError):
        list_audits(store, status="archived")
