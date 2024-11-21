"""Out-of-tolerance findings against a standard and their impact.

When a reference standard is later found out of tolerance, every
certificate issued on work supported by that standard — or by a
standard calibrated against it — since its last good calibration is
suspect. Recording a finding makes that population explicit instead
of relying on memory, and can raise a nonconformance per affected job
so the quality system tracks the follow-up.
"""

import sqlite3
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.records import from_row
from truemark.standards import get_standard
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    parse_decimal,
    require_actor,
    require_code,
    require_text,
)

_COLUMNS = (
    "id, code, standard_id, found_on, deviation, description, reported_by, "
    "status, closed_by, closed_on, resolution"
)


class StandardFinding(NamedTuple):
    id: int
    code: str
    standard_id: int
    found_on: date
    deviation: Decimal
    description: str
    reported_by: str
    status: str
    closed_by: str
    closed_on: date | None
    resolution: str


def _from_row(row: sqlite3.Row) -> StandardFinding:
    return from_row(StandardFinding, row)


def record_finding(
    store: Store,
    *,
    actor: str,
    code: str,
    standard_id: int,
    found_on: str,
    deviation: str,
    description: str,
) -> StandardFinding:
    actor = require_actor(actor)
    code = require_code("code", code)
    if len(code) > 32:
        raise ValidationError("finding code must be at most 32 characters")
    found = parse_date("found_on", found_on)
    deviation_value = parse_decimal("deviation", deviation)
    if deviation_value == 0:
        raise ValidationError("deviation must be non-zero for an out-of-tolerance finding")
    description = require_text("description", description, max_length=1000)
    with store.transaction():
        standard = get_standard(store, standard_id)
        if found < standard.calibrated_on:
            raise ValidationError(
                f"found_on {found} is before standard {standard.code} "
                f"calibration {standard.calibrated_on}"
            )
        if store.query_one("SELECT id FROM standard_findings WHERE code = ?", (code,)):
            raise ConflictError(f"finding code already exists: {code}")
        finding_id = store.insert(
            "INSERT INTO standard_findings (code, standard_id, found_on, deviation,"
            " description, reported_by) VALUES (?, ?, ?, ?, ?, ?)",
            (
                code,
                standard_id,
                found.isoformat(),
                decimal_text(deviation_value),
                description,
                actor,
            ),
        )
        store.audit(
            actor=actor,
            action="standard.finding",
            entity_type="standard",
            entity_id=standard_id,
            detail=f"{code}:{standard.code}:{deviation_value}",
        )
    return get_finding(store, finding_id)


def get_finding(store: Store, finding_id: int) -> StandardFinding:
    row = store.query_one(f"SELECT {_COLUMNS} FROM standard_findings WHERE id = ?", (finding_id,))
    if row is None:
        raise NotFoundError(f"standard finding not found: {finding_id}")
    return _from_row(row)


def list_findings(
    store: Store, *, standard_id: int | None = None, open_only: bool = False
) -> list[StandardFinding]:
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM standard_findings
        WHERE (? IS NULL OR standard_id = ?)
          AND (? = 0 OR status = 'open')
        ORDER BY found_on DESC, code
        """,
        (standard_id, standard_id, 1 if open_only else 0),
    )
    return [_from_row(row) for row in rows]


def close_finding(
    store: Store, *, actor: str, finding_id: int, resolution: str, closed_on: str
) -> StandardFinding:
    """Close a finding once affected work has been dispositioned."""
    actor = require_actor(actor)
    resolution = require_text("resolution", resolution, max_length=1000)
    closed = parse_date("closed_on", closed_on)
    with store.transaction():
        finding = get_finding(store, finding_id)
        if finding.status == "closed":
            raise ConflictError(f"finding {finding.code} is already closed")
        if closed < finding.found_on:
            raise ValidationError(f"closed_on {closed} is before found_on {finding.found_on}")
        store.execute(
            "UPDATE standard_findings SET status = 'closed', closed_by = ?,"
            " closed_on = ?, resolution = ? WHERE id = ?",
            (actor, closed.isoformat(), resolution, finding_id),
        )
        store.audit(
            actor=actor,
            action="standard.finding_close",
            entity_type="standard",
            entity_id=finding.standard_id,
            detail=finding.code,
        )
    return get_finding(store, finding_id)
