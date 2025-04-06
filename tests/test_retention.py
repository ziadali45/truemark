"""Retention reporting buckets."""

import pytest

from helpers import make_completed_job
from truemark.errors import ValidationError
from truemark.retention import retention_cutoff, retention_report
from truemark.store import Store


def test_retention_buckets_and_cutoff(store: Store) -> None:
    make_completed_job(store)
    buckets = {bucket.record_type: bucket for bucket in retention_report(store, as_of="2026-12-25")}
    jobs = buckets["calibration_jobs"]
    assert jobs.total == 1
    assert jobs.within_retention == 1
    assert jobs.eligible_for_archive == 0
    assert jobs.oldest_on is not None
    future = {bucket.record_type: bucket for bucket in retention_report(store, as_of="2040-01-01")}
    assert future["calibration_jobs"].eligible_for_archive == 1
    assert retention_cutoff(as_of="2026-12-25", retention_years=7).year == 2019
    with pytest.raises(ValidationError, match="retention_years"):
        retention_report(store, as_of="2026-12-25", retention_years=0)
