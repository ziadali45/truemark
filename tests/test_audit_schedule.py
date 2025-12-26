"""Programme entries scheduled into audits, outcomes, coverage."""

import pytest

from helpers import ACTOR
from truemark.audit_planning import coverage_report, create_entry, get_entry
from truemark.audit_schedule import (
    link_audit,
    list_links,
    programme_outcomes,
    schedule_entry,
    sync_entry,
)
from truemark.audits import cancel_audit, complete_audit, create_audit, get_audit, start_audit
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store


def _entry(store: Store) -> int:
    fields = {"actor": ACTOR, "year": 2027, "area": "Torque calibration", "clause": "7.5"}
    entry = create_entry(store, risk="medium", owner="qm", first_planned_on="2027-02-15", **fields)
    return entry.id


def _schedule(store: Store, entry_id: int, planned: str = "2027-02-15", code: str = "IA-T1"):
    return schedule_entry(
        store,
        actor=ACTOR,
        entry_id=entry_id,
        planned_on=planned,
        code=code,
        lead_auditor="qm",
        scheduled_on="2027-01-10",
    )


def test_schedule_creates_audit_and_outcome_reads_back(store: Store) -> None:
    entry_id = _entry(store)
    link = _schedule(store, entry_id)
    audit = get_audit(store, link.audit_id)
    assert audit.scope == "Torque calibration" and audit.planned_on.isoformat() == "2027-02-15"
    assert get_entry(store, entry_id).status == "scheduled"
    outcomes = programme_outcomes(store, entry_id)
    assert [row.status for row in outcomes] == ["planned", "unscheduled"]
    start_audit(store, actor=ACTOR, audit_id=audit.id, started_on="2027-02-15")
    complete_audit(
        store, actor=ACTOR, audit_id=audit.id, completed_on="2027-02-16", conclusion="effective"
    )
    done = programme_outcomes(store, entry_id)[0]
    assert done.status == "completed" and done.conclusion == "effective"
    assert done.audit_code == "IA-T1" and done.completed_on is not None
    coverage = coverage_report(store, year=2027, as_of="2027-03-01")
    assert coverage[0].completed == 1 and not coverage[0].uncovered
    assert sync_entry(store, actor=ACTOR, entry_id=entry_id).status == "scheduled"
    second = _schedule(store, entry_id, planned="2027-08-15", code="IA-T2")
    start_audit(store, actor=ACTOR, audit_id=second.audit_id, started_on="2027-08-15")
    complete_audit(
        store, actor=ACTOR, audit_id=second.audit_id, completed_on="2027-08-16", conclusion="ok"
    )
    assert sync_entry(store, actor=ACTOR, entry_id=entry_id).status == "completed"
    with pytest.raises(BlockedError, match="completed"):
        _schedule(store, entry_id, code="IA-T3")


def test_schedule_refusals_and_replacement_after_cancel(store: Store) -> None:
    entry_id = _entry(store)
    with pytest.raises(ValidationError, match="not a planned date"):
        _schedule(store, entry_id, planned="2027-03-15")
    with pytest.raises(ValidationError, match="does not exist"):
        _schedule(store, 9999)
    link = _schedule(store, entry_id)
    with pytest.raises(ConflictError, match="already scheduled"):
        _schedule(store, entry_id, code="IA-T9")
    cancel_audit(store, actor=ACTOR, audit_id=link.audit_id, reason="auditor ill")
    replacement = _schedule(store, entry_id, code="IA-T1B")
    assert replacement.id == link.id and replacement.audit_id != link.audit_id
    assert len(list_links(store, entry_id)) == 1
    assert programme_outcomes(store, entry_id)[0].audit_code == "IA-T1B"


def test_link_existing_audit_validates_scope_and_clash(store: Store) -> None:
    entry_id = _entry(store)
    audit_fields = {"actor": ACTOR, "lead_auditor": "qm", "planned_on": "2027-02-15"}
    stray = create_audit(store, code="IA-X1", title="Mass audit", scope="Mass lab", **audit_fields)
    with pytest.raises(ValidationError, match="scope"):
        link_audit(
            store,
            actor=ACTOR,
            entry_id=entry_id,
            audit_id=stray.id,
            planned_on="2027-02-15",
            linked_on="2027-01-10",
        )
    matching = create_audit(
        store,
        actor=ACTOR,
        code="IA-X2",
        title="Torque audit",
        scope="Torque calibration",
        lead_auditor="qm",
        planned_on="2027-02-20",
    )
    link = link_audit(
        store,
        actor=ACTOR,
        entry_id=entry_id,
        audit_id=matching.id,
        planned_on="2027-02-15",
        linked_on="2027-01-10",
    )
    assert link.audit_id == matching.id
    with pytest.raises(ConflictError, match="already linked"):
        link_audit(
            store,
            actor=ACTOR,
            entry_id=entry_id,
            audit_id=matching.id,
            planned_on="2027-08-15",
            linked_on="2027-01-11",
        )
    cancelled = create_audit(
        store,
        actor=ACTOR,
        code="IA-X3",
        title="Torque audit",
        scope="Torque calibration",
        lead_auditor="qm",
        planned_on="2027-08-15",
    )
    cancel_audit(store, actor=ACTOR, audit_id=cancelled.id)
    with pytest.raises(BlockedError, match="cancelled"):
        link_audit(
            store,
            actor=ACTOR,
            entry_id=entry_id,
            audit_id=cancelled.id,
            planned_on="2027-08-15",
            linked_on="2027-01-11",
        )
