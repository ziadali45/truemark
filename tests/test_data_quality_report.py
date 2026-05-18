"""Run summary and breakdown reporting over stored findings."""

import pytest

from helpers import ACTOR
from test_data_quality import _seeded_run
from truemark.data_quality_findings import resolve_finding, run_findings
from truemark.data_quality_report import run_summary, severity_breakdown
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
