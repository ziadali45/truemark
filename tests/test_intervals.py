"""Interval adjustment advice from as-found drift."""

from helpers import make_completed_job, make_customer, make_instrument
from truemark.intervals import fleet_interval_advice, interval_advice
from truemark.store import Store


def test_out_of_tolerance_as_found_shortens_interval(store: Store) -> None:
    job = make_completed_job(store)
    advice = interval_advice(store, job.instrument_id)
    assert advice.action == "shorten"
    assert advice.jobs_considered == 1
    assert advice.worst_ratio == "1.8"
    assert advice.recommended_months == advice.current_months // 2
    assert "exceeded tolerance" in advice.rationale


def test_no_history_keeps_interval_and_fleet_orders(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    advice = interval_advice(store, instrument.id)
    assert advice.action == "keep"
    assert advice.jobs_considered == 0
    assert advice.recommended_months == advice.current_months
    make_completed_job(store, code="JOB-DRIFT")
    fleet = fleet_interval_advice(store)
    assert fleet[0].action == "shorten"
    assert fleet[-1].action == "keep"
