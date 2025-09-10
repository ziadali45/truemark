"""Per-entity exports: one set-based query each, codes not internal ids.

Joining to codes keeps an export readable and portable; internal ids would
mean nothing outside the database that produced the file. Column lists are
derived from each query's select list, never restated beside it.
"""

import sqlite3
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from truemark.errors import ValidationError
from truemark.exporting import ExportResult, Scalar, select_fields, write_export
from truemark.specs import JobStatus
from truemark.store import Store


def _run(
    store: Store,
    entity: str,
    sql: str,
    params: tuple[object, ...],
    file_format: str,
    output: Path | None,
    force: bool,
) -> ExportResult:
    columns = select_fields(sql)
    rows: list[sqlite3.Row] = store.query_all(sql, params)
    data: list[dict[str, Scalar]] = [{column: row[column] for column in columns} for row in rows]
    return write_export(
        entity=entity,
        rows=data,
        columns=columns,
        file_format=file_format,
        output=output,
        force=force,
    )


Exporter = Callable[..., ExportResult]


def simple_exporter(entity: str, sql: str) -> Exporter:
    """Build a no-filter exporter for one entity query."""

    def export(
        store: Store,
        *,
        file_format: str = "csv",
        output: Path | None = None,
        force: bool = False,
    ) -> ExportResult:
        return _run(store, entity, sql, (), file_format, output, force)

    return export


_JOB_SQL = """
    SELECT j.code, c.code AS customer_code, i.code AS instrument_code,
           t.code AS technician_code, s.code AS standard_code, j.status,
           j.received_on, j.promised_on, j.completed_on, j.price_cents, j.notes
    FROM calibration_jobs j
    JOIN instruments i ON i.id = j.instrument_id
    JOIN customers c ON c.id = i.customer_id
    LEFT JOIN technicians t ON t.id = j.technician_id
    LEFT JOIN reference_standards s ON s.id = j.standard_id
    WHERE (? IS NULL OR j.status = ?)
    ORDER BY j.received_on, j.code
"""


def export_jobs(
    store: Store,
    *,
    file_format: str = "csv",
    output: Path | None = None,
    force: bool = False,
    status: JobStatus | None = None,
) -> ExportResult:
    status_value = status.value if status else None
    params = (status_value, status_value)
    return _run(store, "jobs", _JOB_SQL, params, file_format, output, force)


_CERTIFICATE_SQL = """
    SELECT cert.number, j.code AS job_code, c.code AS customer_code,
           i.code AS instrument_code, cert.issued_on, cert.issued_by,
           cert.result, cert.next_due_on
    FROM certificates cert
    JOIN calibration_jobs j ON j.id = cert.job_id
    JOIN instruments i ON i.id = j.instrument_id
    JOIN customers c ON c.id = i.customer_id
    ORDER BY cert.issued_on, cert.number
"""

export_certificates = simple_exporter("certificates", _CERTIFICATE_SQL)

_INVOICE_SQL = """
    SELECT inv.number, c.code AS customer_code, inv.status, inv.issued_on,
           j.code AS job_code, l.description, l.amount_cents
    FROM invoices inv
    JOIN customers c ON c.id = inv.customer_id
    JOIN invoice_lines l ON l.invoice_id = inv.id
    JOIN calibration_jobs j ON j.id = l.job_id
    ORDER BY inv.number, l.id
"""

# One row per invoice line, so amounts sum straight from the file.
export_invoices = simple_exporter("invoices", _INVOICE_SQL)

_DUE_SQL = """
    SELECT c.code AS customer_code, i.code AS instrument_code, i.description,
           i.serial, i.last_calibrated_on, i.next_due_on,
           CAST(julianday(i.next_due_on) - julianday(?) AS INTEGER) AS days_until_due,
           i.next_due_on < ? AS overdue
    FROM instruments i
    JOIN customers c ON c.id = i.customer_id
    WHERE i.status = 'active' AND i.next_due_on IS NOT NULL AND i.next_due_on <= ?
    ORDER BY i.next_due_on, i.code
"""


def export_due(
    store: Store,
    *,
    as_of: date,
    within_days: int = 30,
    file_format: str = "csv",
    output: Path | None = None,
    force: bool = False,
) -> ExportResult:
    if within_days < 0:
        raise ValidationError(f"within_days must not be negative, got {within_days}")
    horizon = as_of + timedelta(days=within_days)
    params = (as_of.isoformat(), as_of.isoformat(), horizon.isoformat())
    return _run(store, "due", _DUE_SQL, params, file_format, output, force)
