"""Reference standards: traceability chain, calibration expiry, uncertainty.

A standard may only support calibration work while it is active and inside
its calibration interval; expiry checks live here so jobs and certificates
share one definition.
"""

import sqlite3
from datetime import date
from decimal import Decimal

from truemark.dates import parse_date
from truemark.errors import ConflictError, ExpiredStandardError, NotFoundError, ValidationError
from truemark.specs import ReferenceStandard
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    parse_decimal,
    require_actor,
    require_code,
    require_text,
)

_COLUMNS = (
    "id, code, name, serial, traceability_ref, calibrated_on, expires_on, uncertainty, unit, active"
)


def _from_row(row: sqlite3.Row) -> ReferenceStandard:
    return ReferenceStandard(
        id=int(row["id"]),
        code=str(row["code"]),
        name=str(row["name"]),
        serial=str(row["serial"]),
        traceability_ref=str(row["traceability_ref"]),
        calibrated_on=date.fromisoformat(str(row["calibrated_on"])),
        expires_on=date.fromisoformat(str(row["expires_on"])),
        uncertainty=Decimal(str(row["uncertainty"])),
        unit=str(row["unit"]),
        active=bool(row["active"]),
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
    uncertainty_value = parse_decimal("uncertainty", uncertainty)
    if uncertainty_value < 0:
        raise ValidationError("uncertainty must not be negative")
    unit = require_text("unit", unit, max_length=32)
    with store.transaction():
        if (
            store.query_one("SELECT id FROM reference_standards WHERE code = ?", (code,))
            is not None
        ):
            raise ConflictError(f"reference standard code already exists: {code}")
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
        store.audit(
            actor=actor,
            action="standard.create",
            entity_type="standard",
            entity_id=standard_id,
            detail=code,
        )
    return get_standard(store, standard_id)


def get_standard(store: Store, standard_id: int) -> ReferenceStandard:
    row = store.query_one(
        f"SELECT {_COLUMNS} FROM reference_standards WHERE id = ?", (standard_id,)
    )
    if row is None:
        raise NotFoundError(f"reference standard not found: {standard_id}")
    return _from_row(row)


def get_standard_by_code(store: Store, code: str) -> ReferenceStandard:
    row = store.query_one(
        f"SELECT {_COLUMNS} FROM reference_standards WHERE code = ?", (code.strip(),)
    )
    if row is None:
        raise NotFoundError(f"reference standard not found: {code}")
    return _from_row(row)


def list_standards(store: Store, *, expiring_before: date | None = None) -> list[ReferenceStandard]:
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM reference_standards
        WHERE (? IS NULL OR expires_on <= ?)
        ORDER BY expires_on, code
        """,
        (
            expiring_before.isoformat() if expiring_before else None,
            expiring_before.isoformat() if expiring_before else None,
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
        if not standard.active:
            raise ConflictError(f"reference standard {standard.code} is already retired")
        store.execute("UPDATE reference_standards SET active = 0 WHERE id = ?", (standard_id,))
        store.audit(
            actor=actor,
            action="standard.retire",
            entity_type="standard",
            entity_id=standard_id,
            detail=standard.code,
        )
    return get_standard(store, standard_id)
