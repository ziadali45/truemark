"""Nonconformances raised against a calibration job.

An open nonconformance blocks certificate issuance; closing one requires a
recorded resolution so the quality record explains itself.
"""

from truemark.dates import parse_date
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.jobs import get_job
from truemark.records import audit_change, count_where, from_row, insert_fields, list_filtered
from truemark.specs import Nonconformance, NonconformanceStatus, Severity
from truemark.store import Store
from truemark.validation import parse_enum, require_code, require_text

_COLUMNS = (
    "id, job_id, code, severity, description, status, opened_by, opened_on, "
    "closed_by, closed_on, resolution"
)


def parse_severity(value: str) -> Severity:
    return parse_enum("severity", Severity, value)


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
    code = require_code("code", code)
    description = require_text("description", description, max_length=1000)
    opened = parse_date("opened_on", opened_on)
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        if opened < job.received_on:
            raise ValidationError(f"opened_on {opened} is before job received_on {job.received_on}")
        if store.query_one("SELECT id FROM nonconformances WHERE code = ?", (code,)):
            raise ConflictError(f"nonconformance code already exists: {code}")
        nc_id = insert_fields(
            store,
            "nonconformances",
            {
                "job_id": job_id,
                "code": code,
                "severity": severity.value,
                "description": description,
                "opened_by": actor,
                "opened_on": opened.isoformat(),
            },
        )
        audit_change(
            store,
            actor,
            "nonconformance.open",
            "nonconformance",
            nc_id,
            f"{job.code}:{code}:{severity.value}",
        )
    return get_nonconformance(store, nc_id)


def get_nonconformance(store: Store, nc_id: int) -> Nonconformance:
    row = store.query_one(f"SELECT {_COLUMNS} FROM nonconformances WHERE id = ?", (nc_id,))
    if row is None:
        raise NotFoundError(f"nonconformance not found: {nc_id}")
    return from_row(Nonconformance, row)


def list_nonconformances(
    store: Store,
    *,
    job_id: int | None = None,
    open_only: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[Nonconformance]:
    return list_filtered(
        store,
        Nonconformance,
        "nonconformances",
        _COLUMNS,
        [("job_id", job_id), ("status", "open" if open_only else None)],
        "opened_on, code",
        (limit, offset),
    )


def close_nonconformance(
    store: Store, *, actor: str, nc_id: int, resolution: str, closed_on: str
) -> Nonconformance:
    resolution = require_text("resolution", resolution, max_length=1000)
    closed = parse_date("closed_on", closed_on)
    with store.mutation(actor) as actor:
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
        audit_change(store, actor, "nonconformance.close", "nonconformance", nc_id, nc.code)
    return get_nonconformance(store, nc_id)


def open_nonconformance_by_severity(
    store: Store,
    actor: str,
    job_id: int,
    code: str,
    severity: str,
    description: str,
    opened_on: str,
) -> Nonconformance:
    """Open a nonconformance with severity named in operator words."""
    return open_nonconformance(
        store,
        actor=actor,
        job_id=job_id,
        code=code,
        severity=parse_severity(severity),
        description=description,
        opened_on=opened_on,
    )


def open_count_for_job(store: Store, job_id: int) -> int:
    return count_where(
        store,
        "SELECT COUNT(*) FROM nonconformances WHERE job_id = ? AND status = 'open'",
        (job_id,),
    )
