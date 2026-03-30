from helpers import ACTOR
from truemark.certificates import issue_certificate
from truemark.export_entities import export_certificates
from truemark.specs import CalibrationJob
from truemark.store import Store


def test_export_certificates(store: Store, completed_job: CalibrationJob) -> None:
    issue_certificate(
        store, actor=ACTOR, job_id=completed_job.id, number="CERT-1", issued_on="2026-12-11"
    )
    result = export_certificates(store)
    lines = result.content.splitlines()
    assert lines[0] == (
        "number,job_code,customer_code,instrument_code,issued_on,issued_by,result,next_due_on"
    )
    assert lines[1] == "CERT-1,JOB-1,CUST-JOB-1,INST-JOB-1,2026-12-11,alice,pass,2027-12-10"


def test_export_certificates_empty_is_header_only(store: Store) -> None:
    result = export_certificates(store)
    assert result.rows == 0
    assert result.content.count("\n") == 1
