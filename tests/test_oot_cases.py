"""OOT case opening: detection, severity bands, duplicate refusal."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_job, make_point
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.measurements import record_reading
from truemark.oot_cases import failed_points, get_case, list_cases, open_case, severity_for_ratio
from truemark.store import Store


def oot_job(store: Store, code: str = "JOB-OOT", as_found: str = "10.9") -> int:
    job = make_job(store, code=code)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value=as_found)
    return job.id


@pytest.mark.parametrize(
    ("ratio", "band"),
    [
        ("1.01", "marginal"),
        ("1.25", "marginal"),
        ("1.26", "major"),
        ("2", "major"),
        ("2.01", "critical"),
        ("9.5", "critical"),
    ],
)
def test_severity_bands(ratio: str, band: str) -> None:
    assert severity_for_ratio(Decimal(ratio)) == band


def test_severity_refuses_within_tolerance() -> None:
    with pytest.raises(ValidationError, match="within tolerance"):
        severity_for_ratio(Decimal("1"))


def test_open_case_computes_severity_and_window(store: Store) -> None:
    job_id = oot_job(store)
    case = open_case(store, actor=ACTOR, code="OOT-1", job_id=job_id, opened_on="2026-12-05")
    assert (case.severity, case.failed_points, case.status) == ("major", 1, "open")
    assert case.worst_ratio == Decimal("1.8")
    assert case.window_start == date(2025, 12, 5)  # no previous calibration: a year back
    assert [row.code for row in list_cases(store, severity="major")] == ["OOT-1"]
    assert list_cases(store, status="closed") == []


def test_open_case_lookback_overrides_window(store: Store) -> None:
    job_id = oot_job(store, as_found="9.2")  # below the band: ratio 1.6 the other way
    case = open_case(
        store,
        actor=ACTOR,
        code="OOT-2",
        job_id=job_id,
        opened_on="2026-12-05",
        lookback_days=90,
    )
    assert case.window_start == date(2026, 9, 6)
    failures = failed_points(store, job_id)
    assert failures[0].deviation == Decimal("-0.8")
    assert failures[0].excess == Decimal("0.3")


def test_open_case_refuses_clean_job_and_duplicate(store: Store) -> None:
    clean = oot_job(store, code="JOB-OK", as_found="10.4")
    with pytest.raises(ValidationError, match="no out-of-tolerance"):
        open_case(store, actor=ACTOR, code="OOT-3", job_id=clean, opened_on="2026-12-05")
    job_id = oot_job(store, code="JOB-DUP")
    open_case(store, actor=ACTOR, code="OOT-4", job_id=job_id, opened_on="2026-12-05")
    with pytest.raises(ConflictError, match="already has open OOT case OOT-4"):
        open_case(store, actor=ACTOR, code="OOT-5", job_id=job_id, opened_on="2026-12-06")


def test_open_case_validates_dates_and_lookback(store: Store) -> None:
    job_id = oot_job(store)
    with pytest.raises(ValidationError, match="before job received_on"):
        open_case(store, actor=ACTOR, code="OOT-6", job_id=job_id, opened_on="2026-11-30")
    with pytest.raises(ValidationError, match="lookback_days must be positive"):
        open_case(
            store, actor=ACTOR, code="OOT-6", job_id=job_id, opened_on="2026-12-05", lookback_days=0
        )
    with pytest.raises(NotFoundError, match="OOT case not found"):
        get_case(store, 999)
    with pytest.raises(ValidationError, match="severity must be one of"):
        list_cases(store, severity="huge")
