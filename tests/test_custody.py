"""Instrument custody events and overdue returns."""

import pytest

from helpers import ACTOR, make_completed_job, make_customer, make_instrument
from truemark import custody, custody_dispatch
from truemark.errors import ConflictError, ValidationError
from truemark.store import Store


def test_check_in_out_and_history(store: Store) -> None:
    instrument = make_instrument(store, make_customer(store).id)
    event = custody.check_in(
        store,
        actor=ACTOR,
        instrument_id=instrument.id,
        occurred_on="2026-12-10",
        condition="worn",
        expected_return_on="2026-12-17",
        notes="Case scuffed",
    )
    assert event.location == "lab"
    assert event.condition == "worn"
    current = custody.current_custody(store, instrument.id)
    assert current is not None and current.id == event.id
    with pytest.raises(ConflictError, match="already in custody"):
        custody.check_in(store, actor=ACTOR, instrument_id=instrument.id, occurred_on="2026-12-11")
    moved = custody_dispatch.transfer(
        store,
        actor=ACTOR,
        instrument_id=instrument.id,
        occurred_on="2026-12-12",
        location="bench-2",
    )
    assert moved.expected_return_on is not None
    out = custody_dispatch.check_out(
        store, actor=ACTOR, instrument_id=instrument.id, occurred_on="2026-12-16"
    )
    assert out.location == "customer"
    history = custody.custody_history(store, instrument.id)
    assert [item.event_type.value for item in history] == ["check_in", "transfer", "check_out"]
    with pytest.raises(ConflictError, match="not in lab custody"):
        custody_dispatch.check_out(
            store, actor=ACTOR, instrument_id=instrument.id, occurred_on="2026-12-17"
        )


def test_damaged_requires_notes(store: Store) -> None:
    instrument = make_instrument(store, make_customer(store).id)
    with pytest.raises(ValidationError, match="damaged condition requires notes"):
        custody.check_in(
            store,
            actor=ACTOR,
            instrument_id=instrument.id,
            occurred_on="2026-12-10",
            condition="damaged",
        )
    event = custody.check_in(
        store,
        actor=ACTOR,
        instrument_id=instrument.id,
        occurred_on="2026-12-10",
        condition="damaged",
        notes="Cracked display, photographed",
    )
    assert event.condition == "damaged"
    with pytest.raises(ValidationError, match="condition must be one of"):
        custody_dispatch.check_out(
            store,
            actor=ACTOR,
            instrument_id=instrument.id,
            occurred_on="2026-12-11",
            condition="shiny",
        )


def test_check_in_job_must_match_instrument(store: Store) -> None:
    job = make_completed_job(store)
    other = make_instrument(store, make_customer(store, code="OTHER").id, code="INST-2")
    with pytest.raises(ValidationError, match="different instrument"):
        custody.check_in(
            store,
            actor=ACTOR,
            instrument_id=other.id,
            occurred_on="2026-12-10",
            job_id=job.id,
        )
    event = custody.check_in(
        store,
        actor=ACTOR,
        instrument_id=job.instrument_id,
        occurred_on="2026-12-10",
        job_id=job.id,
    )
    assert event.job_id == job.id


def test_overdue_returns(store: Store) -> None:
    instrument = make_instrument(store, make_customer(store).id)
    custody.check_in(
        store,
        actor=ACTOR,
        instrument_id=instrument.id,
        occurred_on="2026-12-01",
        expected_return_on="2026-12-08",
    )
    assert custody_dispatch.overdue_returns(store, as_of="2026-12-08") == []
    overdue = custody_dispatch.overdue_returns(store, as_of="2026-12-11")
    assert len(overdue) == 1
    assert overdue[0].instrument_code == instrument.code
    assert overdue[0].days_overdue == 3
    custody_dispatch.check_out(
        store, actor=ACTOR, instrument_id=instrument.id, occurred_on="2026-12-11"
    )
    assert custody_dispatch.overdue_returns(store, as_of="2026-12-12") == []
