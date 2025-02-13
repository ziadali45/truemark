"""Internal audits, findings, CAPA verification and reporting."""

import pytest

from helpers import ACTOR
from truemark.audit_findings import close_finding, list_findings, raise_finding
from truemark.audits import cancel_audit, complete_audit, create_audit, list_audits, start_audit
from truemark.capa_actions import complete_action, create_action, list_actions
from truemark.capa_verify import verify_action
from truemark.errors import BlockedError, InvalidTransitionError
from truemark.store import Store


def _audit(store: Store, code: str = "IA-2026-1") -> int:
    audit = create_audit(
        store,
        actor=ACTOR,
        code=code,
        title="Annual QMS audit",
        scope="All lab processes",
        lead_auditor="quality-manager",
        planned_on="2026-12-01",
    )
    start_audit(store, actor=ACTOR, audit_id=audit.id, started_on="2026-12-02")
    return audit.id


def _finding(store: Store, audit_id: int, code: str, severity: str, text: str) -> int:
    finding = raise_finding(
        store,
        actor=ACTOR,
        audit_id=audit_id,
        code=code,
        severity=severity,
        description=text,
        raised_on="2026-12-03",
    )
    return finding.id


def _complete(store: Store, audit_id: int) -> object:
    return complete_audit(
        store,
        actor=ACTOR,
        audit_id=audit_id,
        completed_on="2026-12-05",
        conclusion="Effective with actions",
    )


def test_audit_lifecycle_and_major_finding_gate(store: Store) -> None:
    audit_id = _audit(store)
    finding_id = _finding(store, audit_id, "F-1", "major", "Certificates without review")
    with pytest.raises(BlockedError, match="open major"):
        _complete(store, audit_id)
    close_finding(
        store,
        actor=ACTOR,
        finding_id=finding_id,
        closed_on="2026-12-04",
        closure_note="Review step added to checklist",
    )
    _complete(store, audit_id)
    assert [a.code for a in list_audits(store, status="completed")] == ["IA-2026-1"]
    with pytest.raises(BlockedError, match="frozen"):
        _finding(store, audit_id, "F-2", "minor", "Late finding")
    with pytest.raises(InvalidTransitionError):
        cancel_audit(store, actor=ACTOR, audit_id=audit_id)


def test_capa_verification_by_other_person(store: Store) -> None:
    audit_id = _audit(store)
    finding_id = _finding(store, audit_id, "F-1", "minor", "Labels inconsistent")
    action = create_action(
        store,
        actor=ACTOR,
        code="CAPA-1",
        kind="corrective",
        description="Standardise label template",
        owner="sam",
        due_on="2026-12-20",
        finding_id=finding_id,
    )
    with pytest.raises(BlockedError, match="unverified CAPA"):
        close_finding(
            store, actor=ACTOR, finding_id=finding_id, closed_on="2026-12-10", closure_note="done"
        )
    complete_action(
        store,
        actor="sam",
        action_id=action.id,
        completed_on="2026-12-15",
        note="Template v2 in use",
    )
    with pytest.raises(BlockedError, match="other than the owner"):
        verify_action(store, actor="sam", action_id=action.id, verified_on="2026-12-16")
    verified = verify_action(
        store,
        actor="quality-manager",
        action_id=action.id,
        verified_on="2026-12-16",
        note="Sampled 20 labels",
    )
    assert verified.status == "verified"
    closed = close_finding(
        store,
        actor=ACTOR,
        finding_id=finding_id,
        closed_on="2026-12-17",
        closure_note="CAPA verified",
    )
    assert closed.status == "closed"
    assert [a.code for a in list_actions(store, status="verified")] == ["CAPA-1"]
    assert [f.code for f in list_findings(store, audit_id=audit_id, status="closed")] == ["F-1"]
