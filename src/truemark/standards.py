"""Reference standards: traceability chain, calibration expiry, uncertainty.

A standard may only support calibration work while it is active and inside
its calibration interval; expiry checks live here so jobs and certificates
share one definition.
"""

import sqlite3
from datetime import date
from decimal import Decimal

from truemark.dates import parse_date
from truemark.errors import BlockedError, ExpiredStandardError, ValidationError
from truemark.records import (
    audit_created,
    ensure_unique_code,
    flip_active,
    require_row,
    row_day,
    row_int,
    row_optional_int,
    row_text,
)
from truemark.specs import ReferenceStandard
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    page_clause,
    parse_non_negative_decimal,
    require_actor,
    require_code,
    require_text,
)

_COLUMNS = (
    "id, code, name, serial, traceability_ref, calibrated_on, expires_on, uncertainty, unit, "
    "active, parent_standard_id"
)


def _from_row(row: sqlite3.Row) -> ReferenceStandard:
    return ReferenceStandard(
        id=row_int(row, "id"),
        code=row_text(row, "code"),
        name=row_text(row, "name"),
        serial=row_text(row, "serial"),
        traceability_ref=row_text(row, "traceability_ref"),
        calibrated_on=row_day(row, "calibrated_on"),
        expires_on=row_day(row, "expires_on"),
        uncertainty=Decimal(row_text(row, "uncertainty")),
        unit=row_text(row, "unit"),
        active=bool(row["active"]),
        parent_standard_id=row_optional_int(row, "parent_standard_id"),
    )


def create_standard(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    serial: str,
    traceability_ref: str,
    calibrated_on: str,
    expires_on: str,
    uncertainty: str,
    unit: str,
) -> ReferenceStandard:
    actor = require_actor(actor)
    code = require_code("code", code)
    name = require_text("name", name)
    serial = require_text("serial", serial)
    traceability_ref = require_text("traceability_ref", traceability_ref)
    calibrated = parse_date("calibrated_on", calibrated_on)
    expires = parse_date("expires_on", expires_on)
    if expires <= calibrated:
        raise ValidationError(f"expires_on ({expires}) must be after calibrated_on ({calibrated})")
    uncertainty_value = parse_non_negative_decimal("uncertainty", uncertainty)
    unit = require_text("unit", unit, max_length=32)
    with store.transaction():
        ensure_unique_code(store, "reference_standards", code, "reference standard")
        standard_id = store.insert(
            "INSERT INTO reference_standards (code, name, serial, traceability_ref,"
            " calibrated_on, expires_on, uncertainty, unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                name,
                serial,
                traceability_ref,
                calibrated.isoformat(),
                expires.isoformat(),
                decimal_text(uncertainty_value),
                unit,
            ),
        )
        audit_created(store, actor=actor, entity_type="standard", entity_id=standard_id, code=code)
    return get_standard(store, standard_id)


def get_standard(store: Store, standard_id: int) -> ReferenceStandard:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM reference_standards WHERE id = ?",
        (standard_id,),
        f"reference standard not found: {standard_id}",
    )
    return _from_row(row)


def get_standard_by_code(store: Store, code: str) -> ReferenceStandard:
    row = require_row(
        store,
        f"SELECT {_COLUMNS} FROM reference_standards WHERE code = ?",
        (code.strip(),),
        f"reference standard not found: {code}",
    )
    return _from_row(row)


def list_standards(
    store: Store,
    *,
    expiring_before: date | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ReferenceStandard]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM reference_standards
        WHERE (? IS NULL OR expires_on <= ?)
        ORDER BY expires_on, code{clause}
        """,
        (
            expiring_before.isoformat() if expiring_before else None,
            expiring_before.isoformat() if expiring_before else None,
            *page_params,
        ),
    )
    return [_from_row(row) for row in rows]


def require_usable_standard(store: Store, standard_id: int, *, on: date) -> ReferenceStandard:
    """Fetch a standard and refuse expired or retired ones for work on ``on``."""
    standard = get_standard(store, standard_id)
    if not standard.active:
        raise ExpiredStandardError(f"reference standard {standard.code} is retired")
    if standard.is_expired_on(on):
        raise ExpiredStandardError(
            f"reference standard {standard.code} expired on {standard.expires_on}, "
            f"cannot support work on {on}"
        )
    if on < standard.calibrated_on:
        raise ExpiredStandardError(
            f"reference standard {standard.code} was not calibrated until "
            f"{standard.calibrated_on}, cannot support work on {on}"
        )
    return standard


def retire_standard(store: Store, *, actor: str, standard_id: int) -> ReferenceStandard:
    actor = require_actor(actor)
    with store.transaction():
        standard = get_standard(store, standard_id)
        flip_active(
            store,
            actor=actor,
            table="reference_standards",
            entity_type="standard",
            entity_id=standard_id,
            code=standard.code,
            current=standard.active,
            active=False,
            action="standard.retire",
            inactive_word="retired",
            label="reference standard",
        )
    return get_standard(store, standard_id)


def set_parent_standard(
    store: Store, *, actor: str, standard_id: int, parent_id: int | None
) -> ReferenceStandard:
    """Link a standard to the standard it was calibrated against.

    A standard with no parent is a chain root: its traceability rests
    on the external reference recorded at creation. Linking refuses
    self-reference, cycles, unit mismatches, and a parent that was not
    in calibration on the day this standard was calibrated — a chain
    is only as honest as its weakest link.
    """
    actor = require_actor(actor)
    with store.transaction():
        standard = get_standard(store, standard_id)
        if parent_id is not None:
            if parent_id == standard_id:
                raise ValidationError(f"standard {standard.code} cannot be its own parent")
            parent = get_standard(store, parent_id)
            if parent.unit != standard.unit:
                raise BlockedError(
                    f"parent {parent.code} unit {parent.unit!r} does not match "
                    f"{standard.code} unit {standard.unit!r}"
                )
            if not parent.calibrated_on <= standard.calibrated_on <= parent.expires_on:
                raise BlockedError(
                    f"parent {parent.code} was not in calibration on "
                    f"{standard.calibrated_on} when {standard.code} was calibrated "
                    f"(parent interval {parent.calibrated_on} to {parent.expires_on})"
                )
            ancestor: ReferenceStandard | None = parent
            seen: set[int] = set()
            while ancestor is not None:
                if ancestor.id == standard_id or ancestor.id in seen:
                    raise BlockedError(
                        f"linking {standard.code} under {parent.code} would create a cycle"
                    )
                seen.add(ancestor.id)
                ancestor = (
                    get_standard(store, ancestor.parent_standard_id)
                    if ancestor.parent_standard_id is not None
                    else None
                )
        store.execute(
            "UPDATE reference_standards SET parent_standard_id = ? WHERE id = ?",
            (parent_id, standard_id),
        )
        store.audit(
            actor=actor,
            action="standard.parent",
            entity_type="standard",
            entity_id=standard_id,
            detail=f"{standard.code} parent={parent_id}",
        )
    return get_standard(store, standard_id)
