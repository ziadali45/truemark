"""Queue ageing, reviewer workload and outcome statistics."""

import pytest

from test_data_reviews import awaiting_job
from truemark.data_review_decide import approve_review, reject_review
from truemark.data_review_report import pending_queue, review_stats, reviewer_workload
from truemark.data_reviews import list_reviews, submit_review
from truemark.errors import ValidationError
from truemark.store import Store


def _submit(store: Store, code: str, reviewer: str, on: str) -> int:
    job_id = awaiting_job(store, code=code)
    return submit_review(store, actor="alice", job_id=job_id, reviewer=reviewer, on=on).id


def _seeded(store: Store) -> None:
    approve_review(
        store, actor="bob", review_id=_submit(store, "JOB-1", "bob", "2026-12-01"), on="2026-12-03"
    )
    reject_review(
        store,
        actor="bob",
        review_id=_submit(store, "JOB-2", "bob", "2026-12-02"),
        on="2026-12-06",
        reason="redo",
    )
    _submit(store, "JOB-3", "carol", "2026-12-04")
    _submit(store, "JOB-4", "bob", "2026-12-09")


def test_queue_bands_and_reviewer_filter(store: Store) -> None:
    _seeded(store)
    queue = pending_queue(store, as_of="2026-12-10")
    assert [(entry.job_code, entry.age_days, entry.waiting_band) for entry in queue] == [
        ("JOB-3", 6, "overdue"),
        ("JOB-4", 1, "fresh"),
    ]
    assert [
        entry.job_code for entry in pending_queue(store, as_of="2026-12-10", reviewer="bob")
    ] == ["JOB-4"]
    ageing = pending_queue(store, as_of="2026-12-08", reviewer="carol")
    assert ageing[0].waiting_band == "ageing" and ageing[0].age_days == 4


def test_workload_orders_by_pending_then_decided(store: Store) -> None:
    _seeded(store)
    load = {row.reviewer: row for row in reviewer_workload(store)}
    assert (load["bob"].pending, load["bob"].decided) == (1, 2)
    assert (load["bob"].approved, load["bob"].sent_back) == (1, 1)
    assert load["bob"].avg_turnaround_days == 3.0
    assert load["carol"].pending == 1 and load["carol"].avg_turnaround_days == 0.0
    assert reviewer_workload(store)[0].reviewer == "bob"


def test_stats_rates_and_turnaround(store: Store) -> None:
    _seeded(store)
    stats = review_stats(store, as_of="2026-12-10")
    assert (stats.total, stats.pending, stats.approved, stats.rejected) == (4, 2, 1, 1)
    assert stats.changes_requested == 0 and stats.approval_rate_pct == 50.0
    assert stats.avg_turnaround_days == 3.0 and stats.median_turnaround_days == 3.0
    assert stats.oldest_pending_age_days == 6


def test_empty_stats_and_listing_filters(store: Store) -> None:
    stats = review_stats(store, as_of="2026-12-10")
    assert stats.total == 0 and stats.approval_rate_pct == 0.0
    assert stats.oldest_pending_age_days == 0 and pending_queue(store, as_of="2026-12-10") == []
    _seeded(store)
    assert len(list_reviews(store, status="pending")) == 2
    assert len(list_reviews(store, reviewer="carol")) == 1
    with pytest.raises(ValidationError, match="unknown data review status"):
        list_reviews(store, status="maybe")
