from datetime import date

import pytest

from helpers import make_job
from truemark import metrics
from truemark.store import Store


@pytest.fixture(autouse=True)
def clean_counters() -> None:
    metrics.reset_command_stats()


def test_command_counters_accumulate() -> None:
    metrics.record_command("job list", duration_ms=10, ok=True)
    metrics.record_command("job list", duration_ms=30, ok=False)
    metrics.record_command("health", duration_ms=5, ok=True)
    stats = {item.command: item for item in metrics.command_stats()}
    assert stats["job list"].runs == 2
    assert stats["job list"].failures == 1
    assert stats["job list"].average_duration_ms == 20.0
    assert stats["health"].failures == 0
    with pytest.raises(ValueError, match="must not be negative"):
        metrics.record_command("job list", duration_ms=-1, ok=True)


def test_collect_metrics_labels_series(store: Store) -> None:
    make_job(store)
    snapshot = metrics.collect_metrics(store, as_of=date(2026, 12, 25))
    by_name = {(item.name, item.labels): item.value for item in snapshot.series}
    assert by_name[("truemark_jobs", (("status", "received"),))] == 1
    assert by_name[("truemark_open_nonconformances", ())] == 0
    assert snapshot.schema_version >= 43
    actions = [item for item in snapshot.series if item.name == "truemark_audit_entries"]
    assert actions and all(item.value >= 1 for item in actions)


def test_prometheus_rendering_escapes_labels(store: Store) -> None:
    metrics.record_command('job "quoted"', duration_ms=7, ok=True)
    snapshot = metrics.collect_metrics(store, as_of=date(2026, 12, 25))
    text = metrics.render_prometheus(snapshot)
    assert text.startswith("truemark_schema_version ")
    assert 'truemark_command_runs_total{command="job \\"quoted\\""} 1' in text
    assert "truemark_overdue_instruments 0" in text
    assert text.endswith("\n")
