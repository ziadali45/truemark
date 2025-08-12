"""OOT impact population: window, current certificates, snapshots."""

from datetime import date

import pytest

from helpers import (
    ACTOR,
    complete_job,
    make_customer,
    make_instrument,
    make_point,
    make_standard,
    make_technician,
)
from truemark.certificates import issue_certificate
from truemark.errors import NotFoundError, ValidationError
from truemark.jobs import create_job
from truemark.measurements import record_reading
from truemark.oot_cases import open_case
from truemark.oot_impact import assess_case, get_assessment, impact, list_assessments
from truemark.store import Store


def history_job(
    store: Store,
    instrument_id: int,
    code: str,
    received: str,
    completed: date,
    cert: str | None,
    as_found: str = "10.1",
) -> int:
    job = create_job(
        store,
        received_on=received,
        instrument_id=instrument_id,
        code=code,
        actor=ACTOR,
        technician_id=1,
        standard_id=1,
    )
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value=as_found)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.1")
    complete_job(store, job.id, on=completed)
    if cert:
        issued = completed.replace(day=completed.day + 1).isoformat()
        issue_certificate(store, actor=ACTOR, job_id=job.id, number=cert, issued_on=issued)
    return job.id


def seeded_case(store: Store, lookback: int | None = 120) -> int:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    make_technician(store)
    make_standard(store)
    history_job(store, instrument.id, "JOB-OLD", "2026-07-02", date(2026, 7, 10), "CERT-OLD")
    history_job(store, instrument.id, "JOB-PREV", "2026-08-01", date(2026, 8, 10), "CERT-PREV")
    history_job(store, instrument.id, "JOB-NOCERT", "2026-10-01", date(2026, 10, 10), None)
    current = create_job(
        store,
        received_on="2026-12-01",
        code="JOB-NOW",
        actor=ACTOR,
        instrument_id=instrument.id,
        technician_id=1,
        standard_id=1,
    )
    point = make_point(store, current.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="11.2")
    case = open_case(
        store,
        actor=ACTOR,
        code="OOT-IMP",
        job_id=current.id,
        opened_on="2026-12-05",
        lookback_days=lookback,
    )
    return case.id


def test_impact_lists_only_window_work(store: Store) -> None:
    report = impact(store, seeded_case(store))
    assert report.window_start == date(2026, 8, 7)
    assert [cert.number for cert in report.certificates] == ["CERT-PREV"]
    assert [job.job_code for job in report.jobs] == ["JOB-PREV", "JOB-NOCERT"]
    assert report.jobs[1].certificate_number == ""
    assert report.customers == ("ACME",)


def test_default_window_is_previous_calibration(store: Store) -> None:
    case_id = seeded_case(store, lookback=None)
    report = impact(store, case_id)
    assert report.window_start == date(2026, 10, 10)
    assert report.certificates == ()
    assert [job.job_code for job in report.jobs] == ["JOB-NOCERT"]


def test_assessment_snapshots_counts(store: Store) -> None:
    case_id = seeded_case(store)
    first = assess_case(
        store, actor="bob", case_id=case_id, assessed_on="2026-12-06", note="drift since August"
    )
    assert (first.certificates_affected, first.jobs_affected) == (1, 2)
    assert first.customers_affected == 1
    assert get_assessment(store, first.id).note == "drift since August"
    assess_case(store, actor="bob", case_id=case_id, assessed_on="2026-12-07")
    assert [row.id for row in list_assessments(store, case_id)] == [first.id, first.id + 1]


def test_assessment_refusals(store: Store) -> None:
    case_id = seeded_case(store)
    with pytest.raises(ValidationError, match="before opened_on"):
        assess_case(store, actor="bob", case_id=case_id, assessed_on="2026-12-04")
    with pytest.raises(NotFoundError, match="OOT assessment not found"):
        get_assessment(store, 4242)
    with pytest.raises(NotFoundError, match="OOT case not found"):
        impact(store, 4242)
