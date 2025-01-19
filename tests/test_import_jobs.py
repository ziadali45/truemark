"""Job import by related codes."""

import json
from pathlib import Path

from helpers import ACTOR, make_customer, make_instrument, make_standard, make_technician
from truemark.import_more import import_jobs
from truemark.jobs import get_job_by_code
from truemark.store import Store


def test_import_jobs_resolves_codes(store: Store, tmp_path: Path) -> None:
    customer = make_customer(store, code="CUST-J1")
    make_instrument(store, customer.id, code="INST-J1")
    make_technician(store, code="TECH-J1")
    make_standard(store, code="STD-J1")
    rows = [
        {
            "code": "JOB-IMP-1",
            "instrument_code": "INST-J1",
            "received_on": "2026-12-01",
            "technician_code": "TECH-J1",
            "standard_code": "STD-J1",
            "promised_on": "2026-12-10",
            "price": "150.00",
        },
        {"code": "JOB-IMP-2", "instrument_code": "MISSING", "received_on": "2026-12-01"},
    ]
    path = tmp_path / "jobs.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    report = import_jobs(store, actor=ACTOR, path=path)
    assert report.imported == 1
    assert report.failed == 1
    job = get_job_by_code(store, "JOB-IMP-1")
    assert job.price_cents == 15000
    assert job.technician_id is not None
    assert job.standard_id is not None
