import pytest

from helpers import make_procedure
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.procedures import get_procedure, list_procedures, set_procedure_active
from truemark.store import Store


def test_procedure_lifecycle(store: Store) -> None:
    procedure = make_procedure(store)
    assert procedure.active
    assert get_procedure(store, procedure.id).required_competency == 3
    assert [p.code for p in list_procedures(store, instrument_type="caliper")] == ["PROC-CAL"]
    assert list_procedures(store, instrument_type="thermometer") == []
    inactive = set_procedure_active(store, actor="alice", procedure_id=procedure.id, active=False)
    assert not inactive.active
    assert list_procedures(store, active_only=True) == []
    with pytest.raises(ConflictError, match="already inactive"):
        set_procedure_active(store, actor="alice", procedure_id=procedure.id, active=False)


def test_procedure_validation(store: Store) -> None:
    make_procedure(store)
    with pytest.raises(ConflictError, match="already exists"):
        make_procedure(store)
    with pytest.raises(ValidationError, match="required_competency"):
        make_procedure(store, code="PROC-2", level=6)
    with pytest.raises(NotFoundError):
        get_procedure(store, 99)
