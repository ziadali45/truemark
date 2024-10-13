"""Per-entity exports: one set-based query each, codes not internal ids.

Joining to codes keeps an export readable and portable; internal ids would
mean nothing outside the database that produced the file.
"""

from pathlib import Path

from truemark.exporting import ExportResult, Scalar, write_export
from truemark.specs import JobStatus
from truemark.store import Store

JOB_COLUMNS = (
    "code",
    "customer_code",
    "instrument_code",
    "technician_code",
    "standard_code",
    "status",
    "received_on",
    "promised_on",
    "completed_on",
    "price_cents",
    "notes",
)


def export_jobs(
    store: Store,
    *,
    file_format: str = "csv",
    output: Path | None = None,
    force: bool = False,
    status: JobStatus | None = None,
) -> ExportResult:
    status_value = status.value if status else None
    rows = store.query_all(
        """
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
        """,
        (status_value, status_value),
    )
    data: list[dict[str, Scalar]] = [
        {column: row[column] for column in JOB_COLUMNS} for row in rows
    ]
    return write_export(
        entity="jobs",
        rows=data,
        columns=JOB_COLUMNS,
        file_format=file_format,
        output=output,
        force=force,
    )


CERTIFICATE_COLUMNS = (
    "number",
    "job_code",
    "customer_code",
    "instrument_code",
    "issued_on",
    "issued_by",
    "result",
    "next_due_on",
)


def export_certificates(
    store: Store,
    *,
    file_format: str = "csv",
    output: Path | None = None,
    force: bool = False,
) -> ExportResult:
    rows = store.query_all(
        """
        SELECT cert.number, j.code AS job_code, c.code AS customer_code,
               i.code AS instrument_code, cert.issued_on, cert.issued_by,
               cert.result, cert.next_due_on
        FROM certificates cert
        JOIN calibration_jobs j ON j.id = cert.job_id
        JOIN instruments i ON i.id = j.instrument_id
        JOIN customers c ON c.id = i.customer_id
        ORDER BY cert.issued_on, cert.number
        """
    )
    data: list[dict[str, Scalar]] = [
        {column: row[column] for column in CERTIFICATE_COLUMNS} for row in rows
    ]
    return write_export(
        entity="certificates",
        rows=data,
        columns=CERTIFICATE_COLUMNS,
        file_format=file_format,
        output=output,
        force=force,
    )


INVOICE_COLUMNS = (
    "number",
    "customer_code",
    "status",
    "issued_on",
    "job_code",
    "description",
    "amount_cents",
)


def export_invoices(
    store: Store,
    *,
    file_format: str = "csv",
    output: Path | None = None,
    force: bool = False,
) -> ExportResult:
    """One row per invoice line, so amounts sum straight from the file."""
    rows = store.query_all(
        """
        SELECT inv.number, c.code AS customer_code, inv.status, inv.issued_on,
               j.code AS job_code, l.description, l.amount_cents
        FROM invoices inv
        JOIN customers c ON c.id = inv.customer_id
        JOIN invoice_lines l ON l.invoice_id = inv.id
        JOIN calibration_jobs j ON j.id = l.job_id
        ORDER BY inv.number, l.id
        """
    )
    data: list[dict[str, Scalar]] = [
        {column: row[column] for column in INVOICE_COLUMNS} for row in rows
    ]
    return write_export(
        entity="invoices",
        rows=data,
        columns=INVOICE_COLUMNS,
        file_format=file_format,
        output=output,
        force=force,
    )
