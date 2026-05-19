"""Run summary and breakdown reporting over stored findings."""

import pytest

from helpers import ACTOR
from test_data_quality import _seeded_run
from truemark.data_quality import evaluate
from truemark.data_quality_findings import resolve_finding, run_findings
from truemark.data_quality_report import (
    entity_breakdown,
    rule_effectiveness,
    run_summary,
    run_trend,
    severity_breakdown,
)
from truemark.errors import BlockedError
from truemark.store import Store


def test_run_summary_counts_statuses_and_resolution(store: Store) -> None:
    run_id = _seeded_run(store)
    summary = run_summary(store)
    assert summary.run_id == run_id and summary.as_of == "2027-01-20"
    assert summary.rules_evaluated == 2 and summary.findings_count == 2
    assert summary.open_count == 2 and summary.high_open == 1
    assert summary.critical_open == 0 and summary.oldest_age_days == 50
    assert summary.resolution_pct == 0.0
    job_finding = run_findings(store, run_id)[0]
    resolve_finding(
        store, actor=ACTOR, finding_id=job_finding.id, on="2027-01-25", note="job completed"
    )
    after = run_summary(store, run_id)
    assert after.open_count == 1 and after.resolved_count == 1
    assert after.resolution_pct == 50.0 and after.oldest_age_days is None


def test_summary_without_runs_is_blocked_not_empty(store: Store) -> None:
    with pytest.raises(BlockedError, match="no data-quality runs yet"):
        run_summary(store)
    with pytest.raises(BlockedError, match="no data-quality runs yet"):
        severity_breakdown(store)


def test_breakdowns_group_by_severity_and_entity(store: Store) -> None:
    run_id = _seeded_run(store)
    severities = severity_breakdown(store, run_id)
    assert [(row.key, row.findings, row.open_findings) for row in severities] == [
        ("high", 1, 1),
        ("low", 1, 1),
    ]
    assert severities[0].oldest_age_days == 50
    assert severities[1].oldest_age_days is None
    entities = entity_breakdown(store)
    assert [(row.key, row.open_findings) for row in entities] == [("customer", 1), ("job", 1)]


def test_rule_effectiveness_and_trend_across_runs(store: Store) -> None:
    run_id = _seeded_run(store)
    job_finding = run_findings(store, run_id)[0]
    resolve_finding(
        store, actor=ACTOR, finding_id=job_finding.id, on="2027-01-25", note="job completed"
    )
    evaluate(store, actor=ACTOR, as_of="2027-01-27")
    effectiveness = {row.rule_code: row for row in rule_effectiveness(store)}
    stale = effectiveness["DQ-STALE"]
    assert stale.runs == 2 and stale.findings == 2 and stale.resolved == 1
    assert stale.open_findings == 1 and stale.resolution_pct == 50.0
    email = effectiveness["DQ-EMAIL"]
    assert email.findings == 2 and email.waived == 0 and email.resolution_pct == 0.0
    trend = run_trend(store)
    assert [row.as_of for row in trend] == ["2027-01-20", "2027-01-27"]
    assert [row.findings_delta for row in trend] == [None, 0]
    assert trend[0].open_findings == 1 and trend[1].open_findings == 2
    with pytest.raises(BlockedError, match="limit must be between"):
        run_trend(store, limit=0)
