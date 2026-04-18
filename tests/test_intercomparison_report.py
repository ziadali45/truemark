"""Register-level intercomparison reporting."""

from decimal import Decimal

import pytest

from test_intercomparisons import _close, _open, _result
from truemark.errors import ValidationError
from truemark.intercomparison_report import (
    overdue_rounds,
    participant_history,
    participant_record_count,
    register_summary,
)
from truemark.store import Store


def test_participant_history_across_rounds(store: Store) -> None:
    first = _open(store, "IC-A")
    _result(store, first.id, "lab-a", "25.004")
    _result(store, first.id, "lab-b", "25.012")
    _close(store, first.id)
    second = _open(store, "IC-B", opened_on="2027-03-01", closes_on="2027-04-30")
    _result(store, second.id, "lab-a", "25.020", "2027-03-20")
    history = participant_history(store, "lab-a")
    assert [row.code for row in history] == ["IC-B", "IC-A"]
    assert history[0].en_number == Decimal("4")
    assert history[0].verdict == "unsatisfactory"
    assert history[1].verdict == "satisfactory"
    assert participant_record_count(store, "lab-a") == 2
    assert participant_history(store, "lab-unknown") == []
    with pytest.raises(ValidationError, match="participant"):
        participant_history(store, " ")


def test_overdue_and_register_summary(store: Store) -> None:
    stale = _open(store, "IC-OLD")
    _result(store, stale.id, "lab-a", "25.001")
    fresh = _open(store, "IC-NEW", opened_on="2027-03-01", closes_on="2027-04-30")
    _result(store, fresh.id, "lab-a", "25.004", "2027-03-20")
    _result(store, fresh.id, "lab-b", "25.012", "2027-03-21")
    overdue = overdue_rounds(store, as_of="2027-03-15")
    assert [row.code for row in overdue] == ["IC-OLD"]
    assert overdue[0].days_overdue == 43
    assert overdue[0].participants == 1
    summary = register_summary(store, as_of="2027-03-15")
    assert summary.open_rounds == 2
    assert summary.closed_rounds == 0
    assert summary.overdue_rounds == 1
    assert summary.participants == 3
    assert (summary.satisfactory, summary.unsatisfactory) == (2, 1)
