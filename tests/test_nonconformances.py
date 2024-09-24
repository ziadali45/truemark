import pytest

from helpers import ACTOR, make_job, make_store
from truemark.errors import ConflictError, ValidationError
from truemark.nonconformances import (
    close_nonconformance,
    list_nonconformances,
    open_count_for_job,
    open_nonconformance,
    parse_severity,
)
from truemark.specs import NonconformanceStatus, Severity


def test_open_nonconformance() -> None:
    store = make_store()
    job = make_job(store)
    nc = open_nonconformance(
        store,
        actor=ACTOR,
        job_id=job.id,
        code="NC-1",
        severity=Severity.MAJOR,
        description="Standard dropped during handling",
        opened_on="2026-12-03",
    )
    assert nc.status is NonconformanceStatus.OPEN
    assert nc.opened_by == ACTOR
    assert open_count_for_job(store, job.id) == 1
    assert list_nonconformances(store, open_only=True) == [nc]


def test_open_validation() -> None:
    store = make_store()
    job = make_job(store)
    with pytest.raises(ValidationError, match="before job received_on"):
        open_nonconformance(
            store,
            actor=ACTOR,
            job_id=job.id,
            code="NC-1",
            severity=Severity.MINOR,
            description="Too early",
            opened_on="2026-11-01",
        )
    open_nonconformance(
        store,
        actor=ACTOR,
        job_id=job.id,
        code="NC-1",
        severity=Severity.MINOR,
        description="Label smudged",
        opened_on="2026-12-03",
    )
    with pytest.raises(ConflictError):
        open_nonconformance(
            store,
            actor=ACTOR,
            job_id=job.id,
            code="NC-1",
            severity=Severity.MINOR,
            description="Duplicate",
            opened_on="2026-12-04",
        )


def test_parse_severity() -> None:
    assert parse_severity(" Critical ") is Severity.CRITICAL
    with pytest.raises(ValidationError, match="severity must be one of"):
        parse_severity("huge")


def test_close_requires_resolution_and_valid_date() -> None:
    store = make_store()
    job = make_job(store)
    nc = open_nonconformance(
        store,
        actor=ACTOR,
        job_id=job.id,
        code="NC-9",
        severity=Severity.MAJOR,
        description="Fixture slipped",
        opened_on="2026-12-03",
    )
    with pytest.raises(ValidationError, match="resolution"):
        close_nonconformance(
            store, actor=ACTOR, nc_id=nc.id, resolution="  ", closed_on="2026-12-04"
        )
    with pytest.raises(ValidationError, match="before opened_on"):
        close_nonconformance(
            store,
            actor=ACTOR,
            nc_id=nc.id,
            resolution="Refixtured",
            closed_on="2026-12-01",
        )
    closed = close_nonconformance(
        store,
        actor="bob",
        nc_id=nc.id,
        resolution="Refixtured and repeated all points",
        closed_on="2026-12-04",
    )
    assert closed.status is NonconformanceStatus.CLOSED
    assert closed.closed_by == "bob"
    assert open_count_for_job(store, job.id) == 0
    with pytest.raises(ConflictError, match="already closed"):
        close_nonconformance(
            store, actor=ACTOR, nc_id=nc.id, resolution="Again", closed_on="2026-12-05"
        )
