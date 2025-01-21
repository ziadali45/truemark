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


ACTOR_COLUMNS = ("code", "name", "role", "active")

_ACTOR_SQL = """
    SELECT code, name, role, active FROM actors ORDER BY code
"""

export_actors = simple_exporter("actors", ACTOR_COLUMNS, _ACTOR_SQL)

ENVIRONMENT_COLUMNS = (
    "location",
    "temperature_c",
    "humidity_pct",
    "recorded_on",
    "recorded_by",
    "notes",
)

_ENVIRONMENT_SQL = """
    SELECT location, temperature_c, humidity_pct, recorded_on, recorded_by, notes
    FROM environment_readings
    ORDER BY recorded_on, id
"""

export_environment = simple_exporter("environment", ENVIRONMENT_COLUMNS, _ENVIRONMENT_SQL)

CUSTODY_COLUMNS = (
    "instrument_code",
    "customer_code",
    "job_code",
    "event_type",
    "condition",
    "location",
    "handled_by",
    "occurred_on",
    "expected_return_on",
    "notes",
)

_CUSTODY_SQL = """
    SELECT i.code AS instrument_code, c.code AS customer_code,
           j.code AS job_code, e.event_type, e.condition, e.location,
           e.handled_by, e.occurred_on, e.expected_return_on, e.notes
    FROM custody_events e
    JOIN instruments i ON i.id = e.instrument_id
    JOIN customers c ON c.id = i.customer_id
    LEFT JOIN calibration_jobs j ON j.id = e.job_id
    ORDER BY e.occurred_on, e.id
"""

export_custody = simple_exporter("custody", CUSTODY_COLUMNS, _CUSTODY_SQL)

CONTRACT_COLUMNS = (
    "code",
    "customer_code",
    "title",
    "status",
    "starts_on",
    "ends_on",
    "instrument_code",
    "procedure_code",
    "interval_months",
    "price_cents",
    "next_due_on",
)

_CONTRACT_SQL = """
    SELECT k.code, c.code AS customer_code, k.title, k.status,
           k.starts_on, k.ends_on, i.code AS instrument_code,
           p.code AS procedure_code, it.interval_months, it.price_cents,
           it.next_due_on
    FROM service_contracts k
    JOIN customers c ON c.id = k.customer_id
    LEFT JOIN contract_items it ON it.contract_id = k.id
    LEFT JOIN instruments i ON i.id = it.instrument_id
    LEFT JOIN procedures p ON p.id = it.procedure_id
    ORDER BY k.code, it.id
"""

# One row per contract item; an item-less draft still appears once.
export_contracts = simple_exporter("contracts", CONTRACT_COLUMNS, _CONTRACT_SQL)

COMPETENCY_COLUMNS = (
    "technician_code",
    "instrument_type",
    "level",
    "assessed_on",
    "expires_on",
    "assessor",
)

_COMPETENCY_SQL = """
    SELECT t.code AS technician_code, x.instrument_type, x.level,
           x.assessed_on, x.expires_on, x.assessor
    FROM technician_competencies x
    JOIN technicians t ON t.id = x.technician_id
    ORDER BY t.code, x.instrument_type, x.assessed_on
"""

export_competencies = simple_exporter("competencies", COMPETENCY_COLUMNS, _COMPETENCY_SQL)

REMINDER_COLUMNS = (
    "invoice_number",
    "customer_code",
    "level",
    "sent_on",
    "sent_by",
    "channel",
    "note",
)

_REMINDER_SQL = """
    SELECT i.number AS invoice_number, c.code AS customer_code, r.level,
           r.sent_on, r.sent_by, r.channel, r.note
    FROM invoice_reminders r
    JOIN invoices i ON i.id = r.invoice_id
    JOIN customers c ON c.id = i.customer_id
    ORDER BY r.sent_on, i.number, r.level
"""

export_reminders = simple_exporter("reminders", REMINDER_COLUMNS, _REMINDER_SQL)
