from decimal import Decimal

import pytest

from test_procedures import make_procedure
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.procedures import (
    add_procedure_point,
    list_procedure_points,
    set_procedure_active,
)
from truemark.specs import ProcedurePoint
from truemark.store import Store


def add_point(store: Store, procedure_id: int, label: str, sort_order: int = 0) -> ProcedurePoint:
    return add_procedure_point(
        store,
        actor="alice",
        procedure_id=procedure_id,
        label=label,
        nominal="10",
        unit="mm",
        tolerance_plus="0.5",
        tolerance_minus="0.5",
        uncertainty="0.1",
        sort_order=sort_order,
    )


def test_points_listed_in_sort_order() -> None:
    with Store.open(":memory:") as store:
        procedure = make_procedure(store)
        add_point(store, procedure.id, "P2", sort_order=2)
        first = add_point(store, procedure.id, "P1", sort_order=1)
        points = list_procedure_points(store, procedure.id)
    assert [p.label for p in points] == ["P1", "P2"]
    assert first.nominal == Decimal("10")
    assert first.uncertainty == Decimal("0.1")


def test_point_refusals() -> None:
    with Store.open(":memory:") as store:
        procedure = make_procedure(store)
        add_point(store, procedure.id, "P1")
        with pytest.raises(ConflictError, match="already exists"):
            add_point(store, procedure.id, "P1")
        with pytest.raises(ValidationError, match="tolerance_plus must be positive"):
            add_procedure_point(
                store,
                actor="alice",
                procedure_id=procedure.id,
                label="P2",
                nominal="10",
                unit="mm",
                tolerance_plus="0",
                tolerance_minus="0.5",
                uncertainty="0.1",
            )
        set_procedure_active(store, actor="alice", procedure_id=procedure.id, active=False)
        with pytest.raises(BlockedError, match="inactive"):
            add_point(store, procedure.id, "P3")
