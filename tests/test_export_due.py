from datetime import date

import pytest

from helpers import make_customer, make_instrument
from truemark.errors import ValidationError
from truemark.export_entities import export_due
from truemark.store import Store


def test_export_due_flags_overdue() -> None:
    with Store.open(":memory:") as store:
        customer = make_customer(store)
        make_instrument(store, customer.id)  # due 2027-01-31
        result = export_due(store, as_of=date(2027, 2, 15), within_days=0)
        early = export_due(store, as_of=date(2026, 12, 1), within_days=30)
    lines = result.content.splitlines()
    assert lines[1] == ("ACME,CAL-1,Digital caliper,SN-CAL-1,2026-01-31,2027-01-31,-15,1")
    assert early.rows == 0


def test_export_due_refuses_negative_window() -> None:
    with Store.open(":memory:") as store, pytest.raises(ValidationError, match="within_days"):
        export_due(store, as_of=date(2027, 1, 1), within_days=-1)
