from datetime import date

import pytest

from helpers import ACTOR, make_completed_job, make_customer
from truemark import archive_approval as approval
from truemark.archive_batches import assess_archive, get_batch
from truemark.errors import BlockedError, ValidationError
from truemark.legal_holds import (
    active_hold_count,
    hold_age_days,
    list_holds,
    place_hold,
    record_is_held,
    release_hold,
)
from truemark.retention_policy import list_policies, policy_years, set_policy
from truemark.store import Store


def test_policy_upsert_and_default(store: Store) -> None:
    assert policy_years(store, "invoices") == 7
    set_policy(
        store,
        actor=ACTOR,
        record_type="invoices",
        retention_years=10,
        basis="tax law",
        on="2026-12-01",
    )
    updated = set_policy(
        store, actor=ACTOR, record_type="invoices", retention_years=5, on="2026-12-02"
    )
    assert updated.retention_years == 5
    assert policy_years(store, "invoices") == 5
    assert [policy.record_type for policy in list_policies(store)] == ["invoices"]
    with pytest.raises(ValidationError):
        set_policy(store, actor=ACTOR, record_type="widgets", retention_years=5, on="2026-12-02")
    with pytest.raises(ValidationError):
        set_policy(store, actor=ACTOR, record_type="invoices", retention_years=51, on="2026-12-02")


def test_hold_scopes_and_release(store: Store) -> None:
    customer = make_customer(store)
    job = make_completed_job(store)
    by_record = place_hold(
        store,
        actor=ACTOR,
        code="LH-1",
        record_type="calibration_jobs",
        record_id=job.id,
        reason="dispute",
        placed_on="2026-12-20",
    )
    assert record_is_held(store, "calibration_jobs", job.id)
    assert not record_is_held(store, "calibration_jobs", job.id + 99)
    by_customer = place_hold(
        store,
        actor=ACTOR,
        code="LH-2",
        record_type="invoices",
        customer_id=customer.id,
        reason="audit",
        placed_on="2026-12-20",
    )
    assert record_is_held(store, "invoices", 7, customer_id=customer.id)
    assert not record_is_held(store, "invoices", 7, customer_id=customer.id + 1)
    assert active_hold_count(store, "calibration_jobs") == 1
    assert hold_age_days(by_record, as_of=date(2026, 12, 30)) == 10
    released = release_hold(
        store, actor="bob", hold_id=by_record.id, released_on="2026-12-25", reason="settled"
    )
    assert released.status == "released"
    assert not record_is_held(store, "calibration_jobs", job.id)
    assert [hold.code for hold in list_holds(store, status="active")] == ["LH-2"]
    with pytest.raises(BlockedError):
        release_hold(
            store,
            actor="bob",
            hold_id=by_customer.id,
            released_on="2026-12-01",
            reason="early",
        )
    with pytest.raises(BlockedError):
        place_hold(
            store,
            actor=ACTOR,
            code="LH-3",
            record_type="widgets",
            reason="x",
            placed_on="2026-12-20",
        )


def test_archive_batch_lifecycle(store: Store) -> None:
    make_completed_job(store)
    set_policy(
        store, actor=ACTOR, record_type="calibration_jobs", retention_years=1, on="2026-12-01"
    )
    batch = assess_archive(
        store, actor=ACTOR, code="ARC-1", record_type="calibration_jobs", as_of="2028-01-01"
    )
    assert (batch.eligible, batch.held, batch.retention_years) == (1, 0, 1)
    with pytest.raises(BlockedError):
        approval.approve_batch(store, actor=ACTOR, batch_id=batch.id)
    approved = approval.approve_batch(store, actor="bob", batch_id=batch.id)
    assert approved.status == "approved"
    with pytest.raises(BlockedError):
        approval.complete_batch(
            store, actor="bob", batch_id=batch.id, completed_on="2028-01-02", archived=2
        )
    done = approval.complete_batch(
        store, actor="bob", batch_id=batch.id, completed_on="2028-01-02", archived=1
    )
    assert done.status == "completed"
    assert get_batch(store, batch.id).archived == 1
    listed = approval.list_archive_batches(store, status="completed")
    assert [item.code for item in listed] == ["ARC-1"]
    summary = approval.archive_summary(store)
    assert summary["records_archived"] == 1
    assert summary["total_batches"] == 1


def test_archive_held_records_and_reject(store: Store) -> None:
    job = make_completed_job(store)
    place_hold(
        store,
        actor=ACTOR,
        code="LH-9",
        record_type="calibration_jobs",
        record_id=job.id,
        reason="litigation",
        placed_on="2026-12-20",
    )
    batch = assess_archive(
        store,
        actor=ACTOR,
        code="ARC-2",
        record_type="calibration_jobs",
        as_of="2040-01-01",
        retention_years=7,
    )
    assert (batch.eligible, batch.held) == (1, 1)
    rejected = approval.reject_batch(store, actor="bob", batch_id=batch.id)
    assert rejected.status == "rejected"
    assert approval.archive_summary(store)["active_holds"] == 1
    with pytest.raises(ValidationError):
        assess_archive(store, actor=ACTOR, code="ARC-3", record_type="widgets", as_of="2040-01-01")
