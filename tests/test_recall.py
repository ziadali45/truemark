"""Out-of-tolerance findings and recall impact analysis."""

from decimal import Decimal

import pytest

from helpers import ACTOR
from truemark.certificates import issue_certificate
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.nonconformances import list_nonconformances
from truemark.recall import close_finding, get_finding, list_findings, record_finding
from truemark.recall_impact import impact, raise_nonconformances
from truemark.specs import CalibrationJob, ReferenceStandard
from truemark.store import Store


def test_record_and_list_finding(store: Store, standard: ReferenceStandard) -> None:
    finding = record_finding(
        store,
        actor=ACTOR,
        code="FIND-1",
        standard_id=standard.id,
        found_on="2026-12-20",
        deviation="0.021",
        description="Gauge block stack reads 0.021 mm high at 25 mm",
    )
    assert finding.deviation == Decimal("0.021")
    assert finding.status == "open"
    assert get_finding(store, finding.id).code == "FIND-1"
    assert [item.code for item in list_findings(store, open_only=True)] == ["FIND-1"]
    assert list_findings(store, standard_id=999) == []
    audit = store.list_audit(entity_type="standard", entity_id=standard.id)
    assert audit[0].action == "standard.finding"


def test_record_finding_refusals(store: Store, standard: ReferenceStandard) -> None:

    def record(code: str = "FIND-1", **overrides: str) -> object:
        values = {"found_on": "2026-12-20", "deviation": "0.021"}
        values.update(overrides)
        return record_finding(
            store,
            actor=ACTOR,
            code=code,
            standard_id=standard.id,
            found_on=values["found_on"],
            deviation=values["deviation"],
            description="Out of tolerance",
        )

    record()
    with pytest.raises(ConflictError, match="already exists"):
        record()
    with pytest.raises(ValidationError, match="non-zero"):
        record("FIND-2", deviation="0")
    with pytest.raises(ValidationError, match="before standard"):
        record("FIND-3", found_on="2026-01-01")
    with pytest.raises(NotFoundError, match="finding not found"):
        get_finding(store, 999)


def test_impact_includes_certificates_since_calibration(
    store: Store, completed_job: CalibrationJob
) -> None:
    job = completed_job
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11"
    )
    finding = record_finding(
        store,
        actor=ACTOR,
        code="FIND-1",
        standard_id=int(job.standard_id or 0),
        found_on="2026-12-20",
        deviation="-0.015",
        description="Found reading low",
    )
    report = impact(store, finding.id)
    assert [item.number for item in report.certificates] == [certificate.number]
    assert [item.job_code for item in report.jobs] == [job.code]
    assert report.customers == (f"CUST-{job.code}",)


def test_raise_nonconformances_is_idempotent(store: Store, completed_job: CalibrationJob) -> None:
    job = completed_job
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    finding = record_finding(
        store,
        actor=ACTOR,
        code="FIND-9",
        standard_id=int(job.standard_id or 0),
        found_on="2026-12-20",
        deviation="0.02",
        description="Found high",
    )
    first = raise_nonconformances(store, actor=ACTOR, finding_id=finding.id)
    assert first.created == (f"RECALL-FIND-9-{job.code}",)
    assert first.skipped_existing == ()
    second = raise_nonconformances(store, actor=ACTOR, finding_id=finding.id)
    assert second.created == ()
    assert second.skipped_existing == first.created
    raised = list_nonconformances(store, job_id=job.id, open_only=True)
    assert len(raised) == 1
    assert raised[0].severity.value == "major"
    assert "CERT-1" in raised[0].description


def test_close_finding(store: Store, standard: ReferenceStandard) -> None:
    finding = record_finding(
        store,
        actor=ACTOR,
        code="FIND-2",
        standard_id=standard.id,
        found_on="2026-12-20",
        deviation="0.02",
        description="Found high",
    )
    closed = close_finding(
        store,
        actor=ACTOR,
        finding_id=finding.id,
        resolution="Affected certificates reviewed; none required recall",
        closed_on="2026-12-22",
    )
    assert closed.status == "closed"
    assert list_findings(store, open_only=True) == []
    with pytest.raises(ConflictError, match="already closed"):
        close_finding(
            store, actor=ACTOR, finding_id=finding.id, resolution="again", closed_on="2026-12-23"
        )
