"""Exports for quotations, payments, actors, environment and custody."""

from truemark.export_entities import simple_exporter

QUOTATION_COLUMNS = (
    "code",
    "customer_code",
    "status",
    "issued_on",
    "valid_until",
    "instrument_code",
    "procedure_code",
    "description",
    "unit_price_cents",
    "job_code",
)

_QUOTATION_SQL = """
    SELECT q.code, c.code AS customer_code, q.status, q.issued_on, q.valid_until,
           i.code AS instrument_code, p.code AS procedure_code, l.description,
           l.unit_price_cents, j.code AS job_code
    FROM quotations q
    JOIN customers c ON c.id = q.customer_id
    LEFT JOIN quote_lines l ON l.quotation_id = q.id
    LEFT JOIN instruments i ON i.id = l.instrument_id
    LEFT JOIN procedures p ON p.id = l.procedure_id
    LEFT JOIN calibration_jobs j ON j.id = l.job_id
    ORDER BY q.code, l.id
"""


# One row per quote line; a line-less draft still appears once.
export_quotations = simple_exporter("quotations", QUOTATION_COLUMNS, _QUOTATION_SQL)


PAYMENT_COLUMNS = (
    "invoice_number",
    "customer_code",
    "kind",
    "reference",
    "amount_cents",
    "method_or_reason",
    "entry_on",
    "recorded_by",
)

_PAYMENT_SQL = """
    SELECT inv.number AS invoice_number, c.code AS customer_code,
           'payment' AS kind, p.reference, p.amount_cents,
           p.method AS method_or_reason, p.received_on AS entry_on,
           p.recorded_by
    FROM payments p
    JOIN invoices inv ON inv.id = p.invoice_id
    JOIN customers c ON c.id = inv.customer_id
    UNION ALL
    SELECT inv.number, c.code, 'credit_note', cn.code, cn.amount_cents,
           cn.reason, cn.issued_on, cn.issued_by
    FROM credit_notes cn
    JOIN invoices inv ON inv.id = cn.invoice_id
    JOIN customers c ON c.id = inv.customer_id
    ORDER BY entry_on, invoice_number, kind
"""


# Payments and credit notes together, as one money-movement ledger.
export_payments = simple_exporter("payments", PAYMENT_COLUMNS, _PAYMENT_SQL)
