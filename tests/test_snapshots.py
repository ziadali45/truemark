"""Report snapshots: capture, list, compare."""

import pytest

from helpers import ACTOR, make_completed_job, make_customer, make_instrument, make_job
from truemark.errors import ValidationError
from truemark.snapshots import (
    capture_snapshot,
    compare_snapshots,
    list_snapshots,
    snapshot_payload,
)
from truemark.store import Store


def test_lab_summary_snapshot_and_compare(store: Store) -> None:
    make_customer(store)
    before = capture_snapshot(
        store, actor=ACTOR, code="SNAP-Q1", kind="lab_summary", as_of="2026-12-01"
    )
    payload = snapshot_payload(before)
    assert payload["customers"] == 1
    assert payload["completed_jobs"] == 0
    make_completed_job(store)
    after = capture_snapshot(
        store, actor=ACTOR, code="SNAP-Q2", kind="lab_summary", as_of="2026-12-31"
    )
    deltas = {
        delta.key: delta
        for delta in compare_snapshots(store, before_id=before.id, after_id=after.id)
    }
    assert deltas["completed_jobs"].before == 0
    assert deltas["completed_jobs"].after == 1
    assert deltas["completed_jobs"].change == 1
    assert deltas["customers"].change == 1
    listed = list_snapshots(store, kind="lab_summary")
    assert [snap.code for snap in listed] == ["SNAP-Q2", "SNAP-Q1"]


def test_operations_and_quality_snapshots(store: Store) -> None:
    customer = make_customer(store)
    make_instrument(store, customer.id)
    make_job(store, code="JOB-LATE")
    operations = capture_snapshot(
        store, actor=ACTOR, code="OPS-1", kind="operations", as_of="2027-01-20"
    )
    payload = snapshot_payload(operations)
    assert payload["overdue_jobs"] == 1
    assert payload["overdue_critical"] == 1
    assert payload["worst_overdue_days"] == 36
    assert payload["jobs_received"] == 1
    quality = capture_snapshot(
        store, actor=ACTOR, code="QUAL-1", kind="quality", as_of="2027-01-20"
    )
    quality_payload = snapshot_payload(quality)
    assert quality_payload["open_findings"] == 0
    assert quality_payload["overdue_capa"] == 0
    assert quality_payload["certifications_current"] == 0
    with pytest.raises(ValidationError, match="cannot compare"):
        compare_snapshots(store, before_id=operations.id, after_id=quality.id)
    with pytest.raises(ValidationError, match="kind must be one of"):
        capture_snapshot(store, actor=ACTOR, code="BAD-1", kind="finance", as_of="2027-01-20")
