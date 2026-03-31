"""Instrument service history timeline and calibration gaps."""

from helpers import make_job, seeded_instrument
from truemark.history import calibration_gaps, instrument_history
from truemark.specs import CalibrationJob
from truemark.store import Store


def test_history_merges_job_and_calibration_events(
    store: Store, completed_job: CalibrationJob
) -> None:
    events = instrument_history(store, completed_job.instrument_id)
    kinds = [event.kind for event in events]
    assert "job_received" in kinds
    assert "job_completed" in kinds
    dates = [event.occurred_on for event in events]
    assert dates == sorted(dates)
    completed = next(event for event in events if event.kind == "job_completed")
    assert completed.reference == completed_job.code


def test_history_for_fresh_instrument_and_gaps(store: Store) -> None:
    instrument = seeded_instrument(store)
    events = instrument_history(store, instrument.id)
    assert [event.kind for event in events] == ["last_calibration"]
    assert calibration_gaps(store, instrument.id) == []
    make_job(store, code="JOB-HIST")
    gaps = calibration_gaps(store, instrument.id)
    assert gaps == []
