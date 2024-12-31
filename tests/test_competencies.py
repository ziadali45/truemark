"""Technician competency records and assignment gate."""

from datetime import date

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_technician
from truemark.competencies import current_competency, record_competency
from truemark.competencies_report import competency_matrix, expiring_competencies
from truemark.errors import CompetencyError
from truemark.jobs import create_job
from truemark.store import Store


def assess(store: Store, technician_id: int, instrument_type: str = "caliper") -> None:
    fields = {
        "actor": ACTOR,
        "technician_id": technician_id,
        "instrument_type": instrument_type,
        "level": 3,
        "assessed_on": "2026-01-01",
        "expires_on": "2027-01-01",
        "assessor": "qa-lead",
    }
    record_competency(store, **fields)


def make_job_for(store: Store, instrument_id: int, technician_id: int, code: str) -> str:
    fields = {
        "actor": ACTOR,
        "code": code,
        "instrument_id": instrument_id,
        "received_on": "2026-06-01",
        "technician_id": technician_id,
    }
    return create_job(store, **fields).code


def test_assignment_gate_is_opt_in(store: Store) -> None:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    technician = make_technician(store)
    assert make_job_for(store, instrument.id, technician.id, "JOB-1") == "JOB-1"
    assess(store, technician.id, instrument_type="micrometer")
    with pytest.raises(CompetencyError):
        make_job_for(store, instrument.id, technician.id, "JOB-2")
    assess(store, technician.id)
    assert make_job_for(store, instrument.id, technician.id, "JOB-3") == "JOB-3"


def test_expiry_and_matrix(store: Store) -> None:
    technician = make_technician(store)
    assess(store, technician.id)
    current = current_competency(store, technician.id, "caliper", on=date(2026, 6, 1))
    assert current is not None and current.level == 3
    expiring = expiring_competencies(store, as_of="2026-12-15", within_days=30)
    assert [(e.technician_code, e.days_left) for e in expiring] == [(technician.code, 17)]
    matrix = competency_matrix(store, as_of="2026-06-01")
    assert [(row.technician_code, row.instrument_type, row.level) for row in matrix] == [
        (technician.code, "caliper", 3)
    ]
