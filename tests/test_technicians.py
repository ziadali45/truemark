import pytest

from helpers import ACTOR
from truemark.errors import ConflictError, ValidationError
from truemark.store import Store
from truemark.technicians import (
    create_technician,
    get_technician_by_code,
    list_technicians,
    set_technician_active,
)


def test_create_technician_with_competency(store: Store) -> None:
    tech = create_technician(store, actor=ACTOR, code="T01", name="Sam Rivera", competency_level=4)
    assert tech.competency_level == 4
    assert get_technician_by_code(store, "T01") == tech


@pytest.mark.parametrize("level", [0, 6, -1])
def test_competency_level_range(store: Store, level: int) -> None:
    with pytest.raises(ValidationError):
        create_technician(store, actor=ACTOR, code="T01", name="Sam", competency_level=level)


def test_duplicate_and_deactivate(store: Store) -> None:
    tech = create_technician(store, actor=ACTOR, code="T01", name="Sam", competency_level=2)
    with pytest.raises(ConflictError):
        create_technician(store, actor=ACTOR, code="T01", name="Other", competency_level=2)
    set_technician_active(store, actor=ACTOR, technician_id=tech.id, active=False)
    assert list_technicians(store, active_only=True) == []
    assert len(list_technicians(store)) == 1
