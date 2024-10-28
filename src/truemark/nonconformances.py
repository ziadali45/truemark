"""Nonconformances raised against a calibration job.

An open nonconformance blocks certificate issuance; closing one requires a
recorded resolution so the quality record explains itself.
"""

import sqlite3

from truemark.dates import parse_date
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.jobs import get_job
from truemark.records import row_day, row_int, row_optional_day, row_text
from truemark.specs import Nonconformance, NonconformanceStatus, Severity
from truemark.store import Store
from truemark.validation import page_clause, require_actor, require_code, require_text

_COLUMNS = (
    "id, job_id, code, severity, description, status, opened_by, opened_on, "
    "closed_by, closed_on, resolution"
)


def _from_row(row: sqlite3.Row) -> Nonconformance:
    return Nonconformance(
        id=row_int(row, "id"),
        job_id=row_int(row, "job_id"),
        code=row_text(row, "code"),
        severity=Severity(row_text(row, "severity")),
        description=row_text(row, "description"),
        status=NonconformanceStatus(row_text(row, "status")),
        opened_by=row_text(row, "opened_by"),
        opened_on=row_day(row, "opened_on"),
        closed_by=row_text(row, "closed_by"),
        closed_on=row_optional_day(row, "closed_on"),
        resolution=row_text(row, "resolution"),
    )


def parse_severity(value: str) -> Severity:
    try:
        return Severity(value.strip().lower())
    except ValueError:
        names = ", ".join(severity.value for severity in Severity)
        raise ValidationError(f"severity must be one of: {names}; got {value!r}") from None


def open_nonconformance(
    store: Store,
    *,
    actor: str,
    job_id: int,
    code: str,
    severity: Severity,
    description: str,
    opened_on: str,
) -> Nonconformance:
    actor = require_actor(actor)
    code = require_code("code", code)
    description = require_text("description", description, max_length=1000)
    opened = parse_date("opened_on", opened_on)
    with store.transaction():
        job = get_job(store, job_id)
        if opened < job.received_on:
            raise ValidationError(f"opened_on {opened} is before job received_on {job.received_on}")
        if store.query_one("SELECT id FROM nonconformances WHERE code = ?", (code,)):
            raise ConflictError(f"nonconformance code already exists: {code}")
        nc_id = store.insert(
            "INSERT INTO nonconformances (job_id, code, severity, description,"
            " opened_by, opened_on) VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, code, severity.value, description, actor, opened.isoformat()),
        )
        store.audit(
            actor=actor,
            action="nonconformance.open",
            entity_type="nonconformance",
            entity_id=nc_id,
            detail=f"{job.code}:{code}:{severity.value}",
        )
    return get_nonconformance(store, nc_id)


def get_nonconformance(store: Store, nc_id: int) -> Nonconformance:
    row = store.query_one(f"SELECT {_COLUMNS} FROM nonconformances WHERE id = ?", (nc_id,))
    if row is None:
        raise NotFoundError(f"nonconformance not found: {nc_id}")
    return _from_row(row)


def list_nonconformances(
    store: Store,
    *,
    job_id: int | None = None,
    open_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[Nonconformance]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"""
        SELECT {_COLUMNS} FROM nonconformances
        WHERE (? IS NULL OR job_id = ?)
          AND (? = 0 OR status = 'open')
        ORDER BY opened_on, code{clause}
        """,
        (job_id, job_id, 1 if open_only else 0, *page_params),
    )
    return [_from_row(row) for row in rows]


def close_nonconformance(
    store: Store, *, actor: str, nc_id: int, resolution: str, closed_on: str
) -> Nonconformance:
    actor = require_actor(actor)
    resolution = require_text("resolution", resolution, max_length=1000)
    closed = parse_date("closed_on", closed_on)
    with store.transaction():
        nc = get_nonconformance(store, nc_id)
        if nc.status is NonconformanceStatus.CLOSED:
            raise ConflictError(f"nonconformance {nc.code} is already closed")
        if closed < nc.opened_on:
            raise ValidationError(f"closed_on {closed} is before opened_on {nc.opened_on}")
        store.execute(
            "UPDATE nonconformances SET status = 'closed', closed_by = ?,"
            " closed_on = ?, resolution = ? WHERE id = ?",
            (actor, closed.isoformat(), resolution, nc_id),
        )
        store.audit(
            actor=actor,
            action="nonconformance.close",
            entity_type="nonconformance",
            entity_id=nc_id,
            detail=nc.code,
        )
    return get_nonconformance(store, nc_id)


def open_count_for_job(store: Store, job_id: int) -> int:
    row = store.query_one(
        "SELECT COUNT(*) AS n FROM nonconformances WHERE job_id = ? AND status = 'open'",
        (job_id,),
    )
    return int(row["n"]) if row else 0
