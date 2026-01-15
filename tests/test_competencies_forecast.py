"""Coverage cliffs, renewal urgency and horizon headcounts."""

from datetime import date

import pytest

from helpers import ACTOR, make_technician
from truemark.competencies import record_competency
from truemark.competencies_forecast import coverage_at, coverage_cliffs, renewals_due
from truemark.errors import ValidationError
from truemark.store import Store


def _assess(store: Store, code: str, instrument_type: str, expires_on: str) -> None:
    tech = make_technician(store, code=code)
    record_competency(
        store,
        actor=ACTOR,
        technician_id=tech.id,
        instrument_type=instrument_type,
        level=3,
        assessed_on="2026-01-01",
        expires_on=expires_on,
    )


def test_cliff_dates_follow_expiry_order(store: Store) -> None:
    _assess(store, "T1", "caliper", "2027-03-31")
    _assess(store, "T2", "caliper", "2027-06-30")
    _assess(store, "T3", "caliper", "2027-12-31")
    cliffs = coverage_cliffs(store, as_of="2026-12-10")
    assert len(cliffs) == 1
    cliff = cliffs[0]
    assert cliff.competent_now == 3
    assert cliff.next_expiry_on == date(2027, 3, 31)
    # Coverage holds through the expiry date; the drop is next day.
    assert cliff.drops_below_two_on == date(2027, 7, 1)
    assert cliff.drops_below_one_on == date(2028, 1, 1)


def test_already_below_line_reports_as_of(store: Store) -> None:
    _assess(store, "ONLY", "micrometer", "2027-02-28")
    cliff = coverage_cliffs(store, as_of="2026-12-10")[0]
    assert cliff.competent_now == 1
    assert cliff.drops_below_two_on == date(2026, 12, 10)
    assert cliff.drops_below_one_on == date(2027, 3, 1)


def test_expired_competency_does_not_count(store: Store) -> None:
    _assess(store, "OLD", "gauge", "2026-06-30")
    cliff = coverage_cliffs(store, as_of="2026-12-10")[0]
    assert cliff.competent_now == 0
    assert cliff.next_expiry_on is None
    assert cliff.drops_below_one_on == date(2026, 12, 10)


def test_renewals_sole_holders_first(store: Store) -> None:
    _assess(store, "SOLE", "micrometer", "2027-02-15")
    _assess(store, "PAIR1", "caliper", "2027-01-15")
    _assess(store, "PAIR2", "caliper", "2027-01-20")
    _assess(store, "FAR", "caliper", "2028-01-01")
    due = renewals_due(store, as_of="2026-12-10", within_days=90)
    assert [row.technician_code for row in due] == ["SOLE", "PAIR1", "PAIR2"]
    assert due[0].sole_holder is True
    assert due[0].days_left == 67
    assert all(not row.sole_holder for row in due[1:])


def test_coverage_at_horizon(store: Store) -> None:
    _assess(store, "T1", "caliper", "2027-03-31")
    _assess(store, "T2", "caliper", "2027-12-31")
    assert coverage_at(store, as_of="2026-12-10", horizon_days=0) == {"caliper": 2}
    assert coverage_at(store, as_of="2026-12-10", horizon_days=180) == {"caliper": 1}
    assert coverage_at(store, as_of="2026-12-10", horizon_days=400) == {"caliper": 0}


def test_bad_windows_refused(store: Store) -> None:
    with pytest.raises(ValidationError, match="within_days"):
        renewals_due(store, as_of="2026-12-10", within_days=-1)
    with pytest.raises(ValidationError, match="horizon_days"):
        coverage_at(store, as_of="2026-12-10", horizon_days=-5)
    with pytest.raises(ValidationError):
        coverage_cliffs(store, as_of="yesterday-ish")
