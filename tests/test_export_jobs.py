import json

from helpers import make_completed_job, make_job
from truemark.export_entities import export_jobs
from truemark.specs import JobStatus
from truemark.store import Store


def test_export_jobs_csv_uses_codes() -> None:
    with Store.open(":memory:") as store:
        make_job(store, code="JOB-1")
        result = export_jobs(store)
    lines = result.content.splitlines()
    assert lines[0].startswith("code,customer_code,instrument_code")
    assert "JOB-1,CUST-JOB-1,INST-JOB-1,TECH-JOB-1,STD-JOB-1,received" in lines[1]
    assert result.rows == 1


def test_export_jobs_status_filter_json() -> None:
    with Store.open(":memory:") as store:
        make_completed_job(store, code="JOB-DONE")
        make_job(store, code="JOB-OPEN")
        result = export_jobs(store, file_format="json", status=JobStatus.COMPLETED)
    parsed = json.loads(result.content)
    assert [row["code"] for row in parsed] == ["JOB-DONE"]
    assert parsed[0]["completed_on"] == "2026-12-10"
    assert parsed[0]["price_cents"] == 15000
