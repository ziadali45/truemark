import pytest

from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.procedures import (
    create_procedure,
    get_procedure,
    list_procedures,
    set_procedure_active,
)
from truemark.specs import Procedure
from truemark.store import Store


def make_procedure(store: Store, code: str = "PROC-CAL", level: int = 3) -> Procedure:
    return create_procedure(
        store,
        actor="alice",
        code=code,
        name="Caliper calibration",
        instrument_type="caliper",
        required_competency=level,
    )


def test_procedure_lifecycle() -> None:
    with Store.open(":memory:") as store:
        procedure = make_procedure(store)
        assert procedure.active
        assert get_procedure(store, procedure.id).required_competency == 3
        assert [p.code for p in list_procedures(store, instrument_type="caliper")] == ["PROC-CAL"]
        assert list_procedures(store, instrument_type="thermometer") == []
        inactive = set_procedure_active(
            store, actor="alice", procedure_id=procedure.id, active=False
        )
        assert not inactive.active
        assert list_procedures(store, active_only=True) == []
        with pytest.raises(ConflictError, match="already inactive"):
            set_procedure_active(store, actor="alice", procedure_id=procedure.id, active=False)


def test_procedure_validation() -> None:
    with Store.open(":memory:") as store:
        make_procedure(store)
        with pytest.raises(ConflictError, match="already exists"):
            make_procedure(store)
        with pytest.raises(ValidationError, match="required_competency"):
            make_procedure(store, code="PROC-2", level=6)
        with pytest.raises(NotFoundError):
            get_procedure(store, 99)
