"""Stored uncertainty budgets: components attached to a procedure.

The budget belongs to the procedure template, so every job following
that procedure shares one documented budget. Certificates snapshot the
budget at issue time, so later edits to a procedure's components never
rewrite issued history.
"""

import sqlite3
from decimal import Decimal
from typing import NamedTuple

from truemark.errors import NotFoundError, ValidationError
from truemark.procedures import get_procedure
from truemark.records import row_int, row_optional_int, row_text
from truemark.store import Store
from truemark.uncertainty import BudgetComponent, ComponentKind, Distribution

_COLUMNS = (
    "id, procedure_id, name, kind, distribution, estimate, sensitivity, degrees_of_freedom, source"
)


class StoredComponent(NamedTuple):
    id: int
    procedure_id: int
    component: BudgetComponent
    source: str


def parse_kind(value: str) -> ComponentKind:
    try:
        return ComponentKind(value.strip().lower())
    except ValueError:
        names = ", ".join(kind.value for kind in ComponentKind)
        raise ValidationError(f"kind must be one of: {names}; got {value!r}") from None


def parse_distribution(value: str) -> Distribution:
    try:
        return Distribution(value.strip().lower())
    except ValueError:
        names = ", ".join(item.value for item in Distribution)
        raise ValidationError(f"distribution must be one of: {names}; got {value!r}") from None


def _from_row(row: sqlite3.Row) -> StoredComponent:
    return StoredComponent(
        id=row_int(row, "id"),
        procedure_id=row_int(row, "procedure_id"),
        component=BudgetComponent(
            name=row_text(row, "name"),
            kind=ComponentKind(row_text(row, "kind")),
            distribution=Distribution(row_text(row, "distribution")),
            estimate=Decimal(row_text(row, "estimate")),
            sensitivity=Decimal(row_text(row, "sensitivity")),
            degrees_of_freedom=row_optional_int(row, "degrees_of_freedom"),
        ),
        source=row_text(row, "source"),
    )


def get_component(store: Store, component_id: int) -> StoredComponent:
    row = store.query_one(
        f"SELECT {_COLUMNS} FROM uncertainty_components WHERE id = ?", (component_id,)
    )
    if row is None:
        raise NotFoundError(f"uncertainty component not found: {component_id}")
    return _from_row(row)


def list_components(store: Store, procedure_id: int) -> list[StoredComponent]:
    get_procedure(store, procedure_id)
    rows = store.query_all(
        f"SELECT {_COLUMNS} FROM uncertainty_components WHERE procedure_id = ? ORDER BY name",
        (procedure_id,),
    )
    return [_from_row(row) for row in rows]
