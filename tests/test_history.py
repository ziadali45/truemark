"""Instrument service history timeline and calibration gaps."""

from helpers import make_completed_job, make_customer, make_instrument, make_job
from truemark.history import calibration_gaps, instrument_history
from truemark.store import Store


def test_history_merges_job_and_calibration_events(store: Store) -> None:
    job = make_completed_job(store)
    events = instrument_history(store, job.instrument_id)
    kinds = [event.kind for event in events]
    assert "job_received" in kinds
    assert "job_completed" in kinds
    dates = [event.occurred_on for event in events]
    assert dates == sorted(dates)
    completed = next(event for event in events if event.kind == "job_completed")
    assert completed.reference == job.code


def test_history_for_fresh_instrument_and_gaps(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    events = instrument_history(store, instrument.id)
    assert [event.kind for event in events] == ["last_calibration"]
    assert calibration_gaps(store, instrument.id) == []
    make_job(store, code="JOB-HIST")
    gaps = calibration_gaps(store, instrument.id)
    assert gaps == []
