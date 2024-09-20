from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_standard, make_store
from truemark.errors import ConflictError, ExpiredStandardError, ValidationError
from truemark.standards import (
    create_standard,
    list_standards,
    require_usable_standard,
    retire_standard,
)


def test_create_standard_keeps_traceability() -> None:
    store = make_store()
    standard = make_standard(store)
    assert standard.traceability_ref == "NMI-CERT-2026-441"
    assert standard.uncertainty == Decimal("0.002")
    assert standard.is_expired_on(date(2027, 7, 1)) is True
    assert standard.is_expired_on(date(2027, 6, 30)) is False


def test_expiry_must_follow_calibration() -> None:
    store = make_store()
    with pytest.raises(ValidationError, match="must be after"):
        make_standard(store, expires="2026-07-01")
    with pytest.raises(ValidationError):
        create_standard(
            store,
            actor=ACTOR,
            code="STD-2",
            name="X",
            serial="S",
            traceability_ref="T",
            calibrated_on="2026-01-01",
            expires_on="2027-01-01",
            uncertainty="-1",
            unit="mm",
        )


def test_usable_window_enforced() -> None:
    store = make_store()
    standard = make_standard(store)
    assert require_usable_standard(store, standard.id, on=date(2026, 12, 1)) == standard
    with pytest.raises(ExpiredStandardError) as excinfo:
        require_usable_standard(store, standard.id, on=date(2027, 7, 1))
    assert excinfo.value.code == "standard_expired"
    assert excinfo.value.exit_code == 1
    with pytest.raises(ExpiredStandardError):
        require_usable_standard(store, standard.id, on=date(2026, 6, 1))


def test_retire_and_expiring_list() -> None:
    store = make_store()
    soon = make_standard(store, "STD-A", expires="2027-01-31")
    make_standard(store, "STD-B", expires="2028-01-31")
    assert [s.code for s in list_standards(store, expiring_before=date(2027, 6, 1))] == ["STD-A"]
    retire_standard(store, actor=ACTOR, standard_id=soon.id)
    with pytest.raises(ExpiredStandardError, match="retired"):
        require_usable_standard(store, soon.id, on=date(2026, 12, 1))
    with pytest.raises(ConflictError):
        retire_standard(store, actor=ACTOR, standard_id=soon.id)
