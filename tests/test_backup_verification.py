"""Backup verification schedules, drills and overdue alerts."""

from datetime import date

import pytest

from helpers import ACTOR
from truemark.backup_verification import (
    create_schedule,
    deactivate_schedule,
    list_drills,
    list_schedules,
    overdue_alerts,
    record_drill,
    verification_due,
    verification_summary,
)
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store


def _schedule(store: Store, code: str = "BV-1", cadence: int = 30) -> int:
    schedule = create_schedule(
        store,
        actor=ACTOR,
        code=code,
        label="Nightly NAS backup",
        location="/mnt/nas/truemark",
        cadence_days=cadence,
        starts_on="2026-12-01",
    )
    return schedule.id


def test_schedule_creation_defaults_owner_to_actor(store: Store) -> None:
    schedule_id = _schedule(store)
    rows = list_schedules(store, active_only=True)
    assert [row.code for row in rows] == ["BV-1"]
    assert rows[0].owner == ACTOR
    assert schedule_id == 1
    with pytest.raises(ValidationError, match="cadence_days"):
        create_schedule(
            store,
            actor=ACTOR,
            code="BV-X",
            label="x",
            location="y",
            cadence_days=0,
            starts_on="2026-12-01",
        )


def test_drill_recording_rules(store: Store) -> None:
    schedule_id = _schedule(store)
    drill = record_drill(
        store,
        actor=ACTOR,
        schedule_id=schedule_id,
        drilled_on="2026-12-10",
        outcome="passed",
        schema_version=94,
        duration_minutes=12,
    )
    assert drill.outcome == "passed" and drill.duration_minutes == 12
    with pytest.raises(ConflictError, match="already has a drill"):
        record_drill(
            store, actor=ACTOR, schedule_id=schedule_id, drilled_on="2026-12-10", outcome="failed"
        )
    with pytest.raises(ValidationError, match="outcome"):
        record_drill(
            store, actor=ACTOR, schedule_id=schedule_id, drilled_on="2026-12-11", outcome="skipped"
        )
    assert [row.outcome for row in list_drills(store, schedule_id=schedule_id)] == ["passed"]
    deactivate_schedule(store, actor=ACTOR, schedule_id=schedule_id)
    with pytest.raises(BlockedError, match="inactive"):
        record_drill(
            store, actor=ACTOR, schedule_id=schedule_id, drilled_on="2026-12-12", outcome="passed"
        )


def test_failed_drill_does_not_reset_the_clock(store: Store) -> None:
    schedule_id = _schedule(store)
    record_drill(
        store, actor=ACTOR, schedule_id=schedule_id, drilled_on="2026-12-10", outcome="passed"
    )
    record_drill(
        store,
        actor="bob",
        schedule_id=schedule_id,
        drilled_on="2027-01-05",
        outcome="failed",
        note="NAS share unreachable",
    )
    rows = verification_due(store, as_of="2027-01-20")
    assert rows[0].state == "overdue"
    assert rows[0].next_due_on == date(2027, 1, 9)
    assert rows[0].days_overdue == 11
    assert rows[0].last_outcome == "failed"
    assert rows[0].last_passed_on == date(2026, 12, 10)
    assert [row.schedule_code for row in overdue_alerts(store, as_of="2027-01-20")] == ["BV-1"]


def test_never_drilled_and_due_soon_states(store: Store) -> None:
    _schedule(store, code="BV-NEW", cadence=14)
    fresh = verification_due(store, as_of="2026-12-10")
    assert fresh[0].state == "due_soon"
    assert fresh[0].next_due_on == date(2026, 12, 15)
    stale = verification_due(store, as_of="2026-12-20")
    assert stale[0].state == "never_drilled"
    assert stale[0].days_overdue == 5
    summary = {row.state: row for row in verification_summary(store, as_of="2026-12-20")}
    assert summary["never_drilled"].schedules == 1
    assert summary["never_drilled"].worst_overdue_days == 5
    assert summary["ok"].schedules == 0
