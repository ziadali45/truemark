"""Stored uncertainty budgets: components attached to a procedure.

The budget belongs to the procedure template, so every job following
that procedure shares one documented budget. Certificates snapshot the
budget at issue time, so later edits to a procedure's components never
rewrite issued history.
"""

import sqlite3
from decimal import Decimal
from typing import NamedTuple

from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.procedures import get_procedure
from truemark.records import row_int, row_optional_int, row_text
from truemark.store import Store
from truemark.uncertainty import BudgetComponent, ComponentKind, Distribution
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_non_negative_decimal,
    require_actor,
    require_text,
)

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


def add_component(
    store: Store,
    *,
    actor: str,
    procedure_id: int,
    name: str,
    kind: ComponentKind,
    distribution: Distribution,
    estimate: str,
    sensitivity: str = "1",
    degrees_of_freedom: int | None = None,
    source: str | None = None,
) -> StoredComponent:
    actor = require_actor(actor)
    name = require_text("name", name, max_length=100)
    estimate_value = parse_non_negative_decimal("estimate", estimate)
    sensitivity_value = parse_non_negative_decimal("sensitivity", sensitivity)
    if sensitivity_value == 0:
        raise ValidationError("sensitivity must be non-zero")
    if degrees_of_freedom is not None and (
        isinstance(degrees_of_freedom, bool) or degrees_of_freedom < 1
    ):
        raise ValidationError(f"degrees_of_freedom must be >= 1, got {degrees_of_freedom}")
    source_text = optional_text("source", source, max_length=500)
    with store.transaction():
        procedure = get_procedure(store, procedure_id)
        if not procedure.active:
            raise BlockedError(f"procedure {procedure.code} is inactive")
        clash = store.query_one(
            "SELECT id FROM uncertainty_components WHERE procedure_id = ? AND name = ?",
            (procedure_id, name),
        )
        if clash is not None:
            raise ConflictError(f"component already exists on {procedure.code}: {name}")
        component_id = store.insert(
            "INSERT INTO uncertainty_components (procedure_id, name, kind, distribution,"
            " estimate, sensitivity, degrees_of_freedom, source)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                procedure_id,
                name,
                kind.value,
                distribution.value,
                decimal_text(estimate_value),
                decimal_text(sensitivity_value),
                degrees_of_freedom,
                source_text,
            ),
        )
        store.audit(
            actor=actor,
            action="procedure.uncertainty_add",
            entity_type="procedure",
            entity_id=procedure_id,
            detail=f"{procedure.code}:{name}",
        )
    return get_component(store, component_id)
