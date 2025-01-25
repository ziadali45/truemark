"""Competency reports, capacity setters and tax CLI coverage."""

from pathlib import Path

import pytest

from helpers import ACTOR, captured_json, make_customer, make_instrument, make_technician, run_cli
from test_competencies import assess
from test_procedures import make_procedure
from truemark.capacity import set_estimated_minutes, set_weekly_capacity
from truemark.competencies_report import coverage_gaps, expiring_competencies, jobs_at_risk
from truemark.errors import ConflictError, ValidationError
from truemark.jobs import create_job
from truemark.store import Store


def test_coverage_gaps_and_jobs_at_risk(store: Store) -> None:
    technician = make_technician(store, code="TECH-G1")
    assess(store, technician.id)
    assess(store, technician.id, instrument_type="micrometer")
    gaps = coverage_gaps(store, as_of="2026-06-01")
    assert {(gap.instrument_type, gap.risk) for gap in gaps} == {
        ("caliper", "single_point_of_failure"),
        ("micrometer", "single_point_of_failure"),
    }
    gaps = coverage_gaps(store, as_of="2027-06-01")
    assert {gap.risk for gap in gaps} == {"uncovered"}
    with pytest.raises(ValidationError):
        expiring_competencies(store, as_of="2026-06-01", within_days=-1)
    customer = make_customer(store, code="CUST-G1")
    instrument = make_instrument(store, customer.id, code="INST-G1")
    fields = {
        "actor": ACTOR,
        "code": "JOB-G1",
        "instrument_id": instrument.id,
        "received_on": "2026-12-01",
        "technician_id": technician.id,
        "promised_on": "2027-02-01",
    }
    create_job(store, **fields)
    risk = jobs_at_risk(store, as_of="2026-12-15")
    assert [(row.job_code, row.technician_code) for row in risk] == [("JOB-G1", "TECH-G1")]


def test_capacity_setters_and_errors(store: Store) -> None:
    procedure = make_procedure(store)
    updated = set_estimated_minutes(
        store, actor=ACTOR, procedure_id=procedure.id, estimated_minutes=90
    )
    assert updated.estimated_minutes == 90
    with pytest.raises(ConflictError):
        set_estimated_minutes(store, actor=ACTOR, procedure_id=procedure.id, estimated_minutes=90)
    with pytest.raises(ValidationError):
        set_estimated_minutes(store, actor=ACTOR, procedure_id=procedure.id, estimated_minutes=0)
    technician = make_technician(store, code="TECH-C1")
    with pytest.raises(ValidationError):
        set_weekly_capacity(
            store, actor=ACTOR, technician_id=technician.id, weekly_capacity_minutes=10081
        )
    with pytest.raises(ConflictError):
        set_weekly_capacity(
            store, actor=ACTOR, technician_id=technician.id, weekly_capacity_minutes=2400
        )


def test_tax_rate_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    assert run_cli(db, "init") == 0
    capsys.readouterr()
    assert run_cli(db, "tax", "rate", "--actor", ACTOR, "--json") == 0
    assert captured_json(capsys)["tax_rate_pct"] == "0"
    args = ("tax", "rate", "--actor", ACTOR, "--rate", "14", "--json")
    assert run_cli(db, *args) == 0
    assert captured_json(capsys)["tax_rate_pct"] == "14"
