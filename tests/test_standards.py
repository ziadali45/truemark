from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_standard
from truemark.errors import BlockedError, ConflictError, ExpiredStandardError, ValidationError
from truemark.standards import (
    create_standard,
    list_standards,
    require_usable_standard,
    retire_standard,
    set_parent_standard,
)
from truemark.store import Store


def test_create_standard_keeps_traceability(store: Store) -> None:
    standard = make_standard(store)
    assert standard.traceability_ref == "NMI-CERT-2026-441"
    assert standard.uncertainty == Decimal("0.002")
    assert standard.is_expired_on(date(2027, 7, 1)) is True
    assert standard.is_expired_on(date(2027, 6, 30)) is False


def test_expiry_must_follow_calibration(store: Store) -> None:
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


def test_usable_window_enforced(store: Store) -> None:
    standard = make_standard(store)
    assert require_usable_standard(store, standard.id, on=date(2026, 12, 1)) == standard
    with pytest.raises(ExpiredStandardError) as excinfo:
        require_usable_standard(store, standard.id, on=date(2027, 7, 1))
    assert excinfo.value.code == "standard_expired"
    assert excinfo.value.exit_code == 1
    with pytest.raises(ExpiredStandardError):
        require_usable_standard(store, standard.id, on=date(2026, 6, 1))


def test_retire_and_expiring_list(store: Store) -> None:
    soon = make_standard(store, "STD-A", expires="2027-01-31")
    make_standard(store, "STD-B", expires="2028-01-31")
    assert [s.code for s in list_standards(store, expiring_before=date(2027, 6, 1))] == ["STD-A"]
    retire_standard(store, actor=ACTOR, standard_id=soon.id)
    with pytest.raises(ExpiredStandardError, match="retired"):
        require_usable_standard(store, soon.id, on=date(2026, 12, 1))
    with pytest.raises(ConflictError):
        retire_standard(store, actor=ACTOR, standard_id=soon.id)


def test_set_parent_standard_links_and_unlinks(store: Store) -> None:
    parent = make_standard(store, code="STD-ROOT")
    child = make_standard(store, code="STD-CHILD")
    linked = set_parent_standard(store, actor=ACTOR, standard_id=child.id, parent_id=parent.id)
    assert linked.parent_standard_id == parent.id
    unlinked = set_parent_standard(store, actor=ACTOR, standard_id=child.id, parent_id=None)
    assert unlinked.parent_standard_id is None
    audit = store.list_audit(entity_type="standard", entity_id=child.id)
    assert audit[0].action == "standard.parent"


def test_set_parent_standard_refusals(store: Store) -> None:
    parent = make_standard(store, code="STD-ROOT")
    child = make_standard(store, code="STD-CHILD")
    with pytest.raises(ValidationError, match="own parent"):
        set_parent_standard(store, actor=ACTOR, standard_id=child.id, parent_id=child.id)
    set_parent_standard(store, actor=ACTOR, standard_id=child.id, parent_id=parent.id)
    with pytest.raises(BlockedError, match="cycle"):
        set_parent_standard(store, actor=ACTOR, standard_id=parent.id, parent_id=child.id)
    other_unit = create_standard(
        store,
        actor=ACTOR,
        code="STD-TEMP",
        name="Thermometer",
        serial="TH-1",
        traceability_ref="NMI-T-1",
        calibrated_on="2026-07-01",
        expires_on="2027-06-30",
        uncertainty="0.05",
        unit="degC",
    )
    with pytest.raises(BlockedError, match="unit"):
        set_parent_standard(store, actor=ACTOR, standard_id=child.id, parent_id=other_unit.id)
    late_parent = create_standard(
        store,
        actor=ACTOR,
        code="STD-LATE",
        name="Late blocks",
        serial="GB-2",
        traceability_ref="NMI-2",
        calibrated_on="2026-12-01",
        expires_on="2027-12-01",
        uncertainty="0.002",
        unit="mm",
    )
    with pytest.raises(BlockedError, match="not in calibration"):
        set_parent_standard(store, actor=ACTOR, standard_id=child.id, parent_id=late_parent.id)
