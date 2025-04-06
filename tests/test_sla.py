"""Turnaround SLA analytics."""

from helpers import make_completed_job, make_job
from truemark.sla import breach_forecast, sla_by_branch, sla_by_technician, sla_summary
from truemark.store import Store


def test_sla_summary_counts_late_completion(store: Store) -> None:
    make_completed_job(store)
    summary = sla_summary(store, since="2026-12-01", until="2026-12-31")
    assert summary.completed_jobs == 1
    assert summary.on_time_jobs == 1
    assert summary.late_jobs == 0
    assert summary.on_time_percent == "100"
    empty = sla_summary(store, since="2025-01-01", until="2025-01-31")
    assert empty.completed_jobs == 0
    assert empty.on_time_percent == "100"
    by_technician = sla_by_technician(store, since="2026-12-01", until="2026-12-31")
    assert by_technician[0].completed_jobs == 1
    by_branch = sla_by_branch(store, since="2026-12-01", until="2026-12-31")
    assert by_branch[0].group == "unassigned"


def test_breach_forecast_ranks_open_jobs(store: Store) -> None:
    make_job(store, code="JOB-SLA")
    forecast = breach_forecast(store, as_of="2026-12-20")
    assert forecast[0].job_code == "JOB-SLA"
    assert forecast[0].risk == "breached"
    assert forecast[0].days_remaining == -5
    early = breach_forecast(store, as_of="2026-12-01")
    assert early[0].risk == "comfortable"
    watch = breach_forecast(store, as_of="2026-12-10")
    assert watch[0].risk == "watch"
