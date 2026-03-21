from datetime import date

import pytest

from helpers import ACTOR, make_completed_job, make_nonconformance
from truemark.certificates import check_issuable, issue_certificate, list_certificates
from truemark.errors import (
    BlockedError,
    ConflictError,
    ExpiredStandardError,
    OpenNonconformanceError,
)
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.specs import CalibrationJob, Decision, Severity
from truemark.store import Store


def test_completed_measured_job_is_issuable(store: Store, completed_job: CalibrationJob) -> None:
    issued = check_issuable(store, completed_job.id, issued_on=date(2026, 12, 11))
    assert issued is Decision.PASS


def test_fail_result_is_still_issuable(store: Store) -> None:
    job = make_completed_job(store, as_left="11.5")
    assert check_issuable(store, job.id, issued_on=date(2026, 12, 11)) is Decision.FAIL


def test_uncompleted_job_blocked(store: Store, job: CalibrationJob) -> None:
    with pytest.raises(BlockedError, match="only completed"):
        check_issuable(store, job.id, issued_on=date(2026, 12, 11))


def test_open_nonconformance_blocks(store: Store, completed_job: CalibrationJob) -> None:
    make_nonconformance(
        store,
        completed_job.id,
        severity=Severity.MAJOR,
        description="Review pending",
        opened_on="2026-12-09",
    )
    with pytest.raises(OpenNonconformanceError) as excinfo:
        check_issuable(store, completed_job.id, issued_on=date(2026, 12, 11))
    assert excinfo.value.code == "open_nonconformance"
    assert excinfo.value.exit_code == 1


def test_expired_standard_blocks_at_issue_date(store: Store, completed_job: CalibrationJob) -> None:
    with pytest.raises(ExpiredStandardError):
        check_issuable(store, completed_job.id, issued_on=date(2027, 7, 15))


def test_issue_certificate_advances_instrument_due_date(
    store: Store, completed_job: CalibrationJob
) -> None:
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=completed_job.id, number="CERT-2026-001", issued_on="2026-12-11"
    )
    assert certificate.result is Decision.PASS
    assert certificate.issued_by == ACTOR
    # Completed 2026-12-10 with a 12-month interval.
    assert certificate.next_due_on == date(2027, 12, 10)
    instrument = get_instrument(store, get_job(store, completed_job.id).instrument_id)
    assert instrument.last_calibrated_on == date(2026, 12, 10)
    assert instrument.next_due_on == date(2027, 12, 10)
    assert list_certificates(store) == [certificate]


def test_certificate_is_unique_per_job_and_number(
    store: Store, completed_job: CalibrationJob
) -> None:
    issue_certificate(
        store, actor=ACTOR, job_id=completed_job.id, number="CERT-1", issued_on="2026-12-11"
    )
    with pytest.raises(ConflictError):
        issue_certificate(
            store, actor=ACTOR, job_id=completed_job.id, number="CERT-2", issued_on="2026-12-12"
        )
    assert len(list_certificates(store)) == 1
