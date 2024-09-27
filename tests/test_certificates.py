from datetime import date

import pytest

from helpers import ACTOR, make_completed_job, make_job, make_store
from truemark.certificates import check_issuable
from truemark.errors import BlockedError, ExpiredStandardError, OpenNonconformanceError
from truemark.nonconformances import open_nonconformance
from truemark.specs import Decision, Severity


def test_completed_measured_job_is_issuable() -> None:
    store = make_store()
    job = make_completed_job(store)
    assert check_issuable(store, job.id, issued_on=date(2026, 12, 11)) is Decision.PASS


def test_fail_result_is_still_issuable() -> None:
    store = make_store()
    job = make_completed_job(store, as_left="11.5")
    assert check_issuable(store, job.id, issued_on=date(2026, 12, 11)) is Decision.FAIL


def test_uncompleted_job_blocked() -> None:
    store = make_store()
    job = make_job(store)
    with pytest.raises(BlockedError, match="only completed"):
        check_issuable(store, job.id, issued_on=date(2026, 12, 11))


def test_open_nonconformance_blocks() -> None:
    store = make_store()
    job = make_completed_job(store)
    open_nonconformance(
        store,
        actor=ACTOR,
        job_id=job.id,
        code="NC-1",
        severity=Severity.MAJOR,
        description="Review pending",
        opened_on="2026-12-09",
    )
    with pytest.raises(OpenNonconformanceError) as excinfo:
        check_issuable(store, job.id, issued_on=date(2026, 12, 11))
    assert excinfo.value.code == "open_nonconformance"
    assert excinfo.value.exit_code == 1


def test_expired_standard_blocks_at_issue_date() -> None:
    store = make_store()
    job = make_completed_job(store)
    with pytest.raises(ExpiredStandardError):
        check_issuable(store, job.id, issued_on=date(2027, 7, 15))
