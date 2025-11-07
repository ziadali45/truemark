"""Risk-based audit programme planning and coverage."""

import pytest

from helpers import ACTOR
from truemark.audit_planning import (
    audits_per_year,
    coverage_report,
    create_entry,
    frequency_for_risk,
    list_entries,
    planned_dates,
)
from truemark.audits import complete_audit, create_audit, start_audit
from truemark.errors import ConflictError, ValidationError
from truemark.store import Store

ENTRY = {"actor": ACTOR, "year": 2027, "owner": "qm", "first_planned_on": "2027-02-15"}


def test_risk_sets_frequency_and_dates(store: Store) -> None:
    assert [frequency_for_risk(r) for r in ("critical", "high", "medium", "low")] == [1, 3, 6, 12]
    entry = create_entry(store, area="Torque calibration", clause="7.5", risk="high", **ENTRY)
    assert entry.frequency_months == 3 and audits_per_year(entry) == 4
    assert [d.isoformat() for d in planned_dates(entry)] == [
        "2027-02-15",
        "2027-05-15",
        "2027-08-15",
        "2027-11-15",
    ]
    with pytest.raises(ConflictError, match="already covers"):
        create_entry(store, area="Torque calibration", clause="7.5", risk="low", **ENTRY)
    with pytest.raises(ValidationError, match="at least every 3 months"):
        create_entry(store, area="Pressure", risk="high", frequency_months=12, **ENTRY)
    assert [row.area for row in list_entries(store, year=2027)] == ["Torque calibration"]


def test_coverage_flags_uncovered_area(store: Store) -> None:
    create_entry(
        store,
        actor=ACTOR,
        year=2026,
        area="Mass lab",
        clause="6.4",
        risk="medium",
        owner="qm",
        first_planned_on="2026-01-20",
    )
    audit = create_audit(
        store,
        actor=ACTOR,
        code="IA-MASS-1",
        title="Mass lab audit",
        scope="Mass lab",
        lead_auditor="qm",
        planned_on="2026-01-20",
    )
    start_audit(store, actor=ACTOR, audit_id=audit.id, started_on="2026-01-21")
    complete_audit(
        store, actor=ACTOR, audit_id=audit.id, completed_on="2026-01-22", conclusion="ok"
    )
    mid = coverage_report(store, year=2026, as_of="2026-06-30")
    assert [(r.planned_to_date, r.completed, r.uncovered) for r in mid] == [(1, 1, False)]
    end = coverage_report(store, year=2026, as_of="2026-12-31")
    assert [(r.planned_year, r.completed, r.uncovered) for r in end] == [(2, 1, True)]
