"""Archive search and restore drills: scheduling, outcomes, overdue."""

import pytest

from helpers import ACTOR, make_completed_job
from truemark import archive_approval as approval
from truemark.archive_batches import assess_archive
from truemark.archive_drills import (
    cancel_drill,
    complete_drill,
    drill_summary,
    list_drills,
    overdue_drills,
    schedule_drill,
    search_archive,
)
from truemark.errors import BlockedError, ConflictError, InvalidTransitionError, ValidationError
from truemark.store import Store


def _completed_batch(store: Store, code: str = "ARC-D1", note: str = "jobs 2020") -> int:
    batch = assess_archive(
        store,
        actor=ACTOR,
        code=code,
        record_type="calibration_jobs",
        as_of="2040-01-01",
        retention_years=7,
        note=note,
    )
    approval.approve_batch(store, actor="bob", batch_id=batch.id)
    approval.complete_batch(
        store, actor="bob", batch_id=batch.id, completed_on="2040-01-02", archived=0
    )
    return batch.id


def _schedule(store: Store, batch_id: int, code: str, scope: str = "full restore") -> int:
    drill = schedule_drill(
        store,
        actor=ACTOR,
        code=code,
        batch_id=batch_id,
        scope=scope,
        scheduled_on="2040-02-01",
        due_on="2040-02-10",
    )
    return drill.id


def test_search_archive_across_batches(store: Store) -> None:
    make_completed_job(store)
    first = _completed_batch(store)
    second = assess_archive(
        store,
        actor="carol",
        code="ARC-D2",
        record_type="certificates",
        as_of="2040-01-01",
        retention_years=7,
        note="certificates 2019",
    )
    assert [b.id for b in search_archive(store, query="jobs 2020")] == [first]
    assert [b.id for b in search_archive(store, query="carol")] == [second.id]
    assert [b.code for b in search_archive(store, status="completed")] == ["ARC-D1"]
    assert [b.code for b in search_archive(store, record_type="certificates")] == ["ARC-D2"]
    assert search_archive(store, query="no-such-text") == []
    assert search_archive(store, query="%") == []
    with pytest.raises(ValidationError, match="unknown archive batch status"):
        search_archive(store, status="archived")


def test_drill_pass_fail_and_overdue(store: Store) -> None:
    make_completed_job(store)
    batch_id = _completed_batch(store)
    drill_id = _schedule(store, batch_id, "DRILL-1", scope="full batch restore to sandbox")
    with pytest.raises(ConflictError, match="already has a scheduled drill"):
        _schedule(store, batch_id, "DRILL-2", scope="again")
    overdue = overdue_drills(store, as_of="2040-02-15")
    assert [(row.code, row.days_overdue) for row in overdue] == [("DRILL-1", 5)]
    with pytest.raises(ValidationError, match="failure_detail"):
        complete_drill(
            store,
            actor="bob",
            drill_id=drill_id,
            performed_on="2040-02-15",
            duration_minutes=45,
            records_checked=10,
            checksum_verified=False,
        )
    done = complete_drill(
        store,
        actor="bob",
        drill_id=drill_id,
        performed_on="2040-02-16",
        duration_minutes=44,
        records_checked=12,
        checksum_verified=True,
    )
    assert done.status == "passed"
    assert done.checksum_verified is True
    assert overdue_drills(store, as_of="2040-03-01") == []
    summary = drill_summary(store)
    assert summary["drills_by_status"] == {"passed": 1}
    assert summary["completed_batches_never_drilled"] == 0


def test_failed_drill_and_guards(store: Store) -> None:
    make_completed_job(store)
    pending = assess_archive(
        store, actor=ACTOR, code="ARC-D9", record_type="invoices", as_of="2040-01-01"
    )
    with pytest.raises(BlockedError, match="completed batch"):
        schedule_drill(
            store,
            actor=ACTOR,
            code="DRILL-9",
            batch_id=pending.id,
            scope="too soon",
            scheduled_on="2040-02-01",
            due_on="2040-02-10",
        )
    batch_id = _completed_batch(store, code="ARC-D3")
    drill_id = _schedule(store, batch_id, "DRILL-3", scope="sample of 50 records")
    failed = complete_drill(
        store,
        actor="bob",
        drill_id=drill_id,
        performed_on="2040-02-09",
        duration_minutes=90,
        records_checked=50,
        checksum_verified=True,
        failures=2,
        failure_detail="two records unreadable",
    )
    assert failed.status == "failed"
    assert [d.code for d in list_drills(store, batch_id=batch_id, status="failed")] == ["DRILL-3"]
    with pytest.raises(InvalidTransitionError, match="not scheduled"):
        cancel_drill(store, actor=ACTOR, drill_id=drill_id)
