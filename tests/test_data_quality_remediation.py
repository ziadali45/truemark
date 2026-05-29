"""Remediation queue ordering and summary over seeded findings."""

import pytest

from helpers import ACTOR
from test_data_quality import _seeded_run
from truemark.data_quality_findings import acknowledge_finding, run_findings
from truemark.data_quality_remediation import (
    bulk_transition,
    priority_score,
    queue_summary,
    remediation_queue,
)
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store


def test_priority_score_weights_severity_age_and_claim() -> None:
    assert priority_score("critical", 0, "open") == 100
    assert priority_score("high", 70, "open") == 70
    assert priority_score("low", 700, "acknowledged") == 65
    assert priority_score("medium", None, "open") == 30
    with pytest.raises(ValidationError, match="severity"):
        priority_score("urgent", 0, "open")


def test_queue_orders_high_aged_finding_first(store: Store) -> None:
    run_id = _seeded_run(store)
    queue = remediation_queue(store, run_id=run_id)
    assert [row.severity for row in queue] == ["high", "low"]
    assert queue[0].age_days == 50
    assert queue[0].priority_score == 67
    assert queue[0].rule_code == "DQ-STALE"


def test_queue_filters_by_severity_and_entity(store: Store) -> None:
    _seeded_run(store)
    assert [row.entity_kind for row in remediation_queue(store, severity="low")] == ["customer"]
    assert [row.severity for row in remediation_queue(store, entity_kind="job")] == ["high"]
    assert remediation_queue(store, severity="critical") == []
    with pytest.raises(ValidationError, match="limit"):
        remediation_queue(store, limit=0)


def test_queue_summary_names_top_entity_and_rule(store: Store) -> None:
    run_id = _seeded_run(store)
    finding = run_findings(store, run_id)[0]
    acknowledge_finding(store, actor=ACTOR, finding_id=finding.id, on="2027-01-21", note="mine")
    summary = queue_summary(store)
    assert summary.run_id == run_id
    assert (summary.open_findings, summary.acknowledged) == (1, 1)
    assert summary.critical_open == 0
    assert summary.aged_over_90_days == 0
    assert summary.top_entity_kind in ("customer", "job")
    assert summary.top_rule_code in ("DQ-EMAIL", "DQ-STALE")


def test_queue_without_runs_is_blocked(store: Store) -> None:
    with pytest.raises(BlockedError, match="no data-quality runs yet"):
        remediation_queue(store)


def test_bulk_acknowledge_claims_open_and_skips_claimed(store: Store) -> None:
    run_id = _seeded_run(store)
    first = run_findings(store, run_id)[0]
    acknowledge_finding(store, actor=ACTOR, finding_id=first.id, on="2027-01-21", note="mine")
    outcome = bulk_transition(
        store, actor=ACTOR, action="acknowledged", note="triage", on="2027-01-22"
    )
    assert (outcome.considered, outcome.changed, outcome.skipped) == (2, 1, 1)
    assert all(row.status == "acknowledged" for row in remediation_queue(store))


def test_bulk_resolve_closes_filtered_slice_only(store: Store) -> None:
    _seeded_run(store)
    outcome = bulk_transition(
        store,
        actor=ACTOR,
        action="resolved",
        note="job completed",
        severity="high",
        on="2027-01-25",
    )
    with pytest.raises(ValidationError, match="bulk action"):
        bulk_transition(store, actor=ACTOR, action="waived", note="accept all")
    assert (outcome.action, outcome.changed) == ("resolved", 1)
    remaining = remediation_queue(store)
    assert [row.severity for row in remaining] == ["low"]
