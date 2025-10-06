"""Billing: invoices over completed jobs, amounts in integer USD cents.

A job may appear on at most one invoice line ever (unique constraint), so
double-billing is impossible even if two invoices are drafted concurrently;
the check-then-write also runs inside ``BEGIN IMMEDIATE``.
"""

import json
from datetime import date, timedelta
from decimal import Decimal

from truemark.credit import check_credit
from truemark.currency import require_currency
from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import (
    BlockedError,
    ConflictError,
    InvalidTransitionError,
    ValidationError,
)
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.records import (
    audit_change,
    audit_created,
    from_row,
    insert_fields,
    list_records,
    page_sql,
    require_row,
)
from truemark.specs import Invoice, InvoiceLine, InvoiceStatus, JobStatus
from truemark.store import Store
from truemark.tax_jurisdictions import record_invoice_determination
from truemark.validation import decimal_text, require_code


def _lines_for(store: Store, invoice_id: int) -> tuple[InvoiceLine, ...]:
    return tuple(
        list_records(
            store,
            InvoiceLine,
            "SELECT id, invoice_id, job_id, description, amount_cents, loan_id"
            " FROM invoice_lines WHERE invoice_id = ? ORDER BY id",
            (invoice_id,),
        )
    )


def get_invoice(store: Store, invoice_id: int) -> Invoice:
    row = require_row(
        store,
        "SELECT id, customer_id, number, status, issued_on, due_on, tax_rate_pct, tax_cents,"
        " currency FROM invoices WHERE id = ?",
        (invoice_id,),
        f"invoice not found: {invoice_id}",
    )
    lines = _lines_for(store, invoice_id)
    return Invoice(
        id=int(row["id"]),
        customer_id=int(row["customer_id"]),
        number=str(row["number"]),
        status=InvoiceStatus(str(row["status"])),
        issued_on=date.fromisoformat(str(row["issued_on"])) if row["issued_on"] else None,
        total_cents=sum(line.amount_cents for line in lines) + int(row["tax_cents"]),
        lines=lines,
        due_on=date.fromisoformat(str(row["due_on"])) if row["due_on"] else None,
        tax_rate_pct=Decimal(str(row["tax_rate_pct"])),
        tax_cents=int(row["tax_cents"]),
        currency=str(row["currency"]),
    )


def create_invoice(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    number: str,
    job_ids: list[int],
    currency: str = "EGP",
) -> Invoice:
    number = require_code("number", number)
    currency = require_currency("currency", currency)
    if not job_ids:
        raise ValidationError("invoice requires at least one job")
    if len(set(job_ids)) != len(job_ids):
        raise ValidationError("invoice job list contains duplicates")
    with store.mutation(actor) as actor:
        customer = get_customer(store, customer_id)
        if store.query_one("SELECT id FROM invoices WHERE number = ?", (number,)):
            raise ConflictError(f"invoice number already exists: {number}")
        jobs = [get_job(store, job_id) for job_id in job_ids]
        for job in jobs:
            if job.status is not JobStatus.COMPLETED:
                raise BlockedError(
                    f"job {job.code} is {job.status.value}; only completed jobs can be billed"
                )
            instrument = get_instrument(store, job.instrument_id)
            if instrument.customer_id != customer_id:
                raise BlockedError(
                    f"job {job.code} belongs to a different customer than {customer.code}"
                )
        billed = store.query_all(
            "SELECT job_id FROM invoice_lines WHERE job_id IN (SELECT value FROM json_each(?))",
            (json.dumps(job_ids),),
        )
        if billed:
            raise ConflictError(
                f"job already billed: {', '.join(str(row['job_id']) for row in billed)}"
            )
        invoice_id = insert_fields(
            store,
            "invoices",
            {"customer_id": customer_id, "number": number, "currency": currency},
        )
        for job in jobs:
            insert_fields(
                store,
                "invoice_lines",
                {
                    "invoice_id": invoice_id,
                    "job_id": job.id,
                    "description": f"Calibration {job.code}",
                    "amount_cents": job.price_cents,
                },
            )
        audit_created(store, actor=actor, entity_type="invoice", entity_id=invoice_id, code=number)
    return get_invoice(store, invoice_id)


INVOICE_TRANSITIONS: dict[InvoiceStatus, frozenset[InvoiceStatus]] = {
    InvoiceStatus.DRAFT: frozenset({InvoiceStatus.ISSUED, InvoiceStatus.VOID}),
    InvoiceStatus.ISSUED: frozenset({InvoiceStatus.PAID, InvoiceStatus.VOID}),
    InvoiceStatus.PAID: frozenset(),
    InvoiceStatus.VOID: frozenset(),
}


def transition_invoice(
    store: Store, *, actor: str, invoice_id: int, target: InvoiceStatus, on: str | None = None
) -> Invoice:
    with store.mutation(actor) as actor:
        invoice = get_invoice(store, invoice_id)
        if target not in INVOICE_TRANSITIONS[invoice.status]:
            raise InvalidTransitionError(
                f"invoice {invoice.number} cannot move from {invoice.status.value} "
                f"to {target.value}"
            )
        issued_on = invoice.issued_on
        due_on = invoice.due_on
        rate = invoice.tax_rate_pct
        tax_cents = invoice.tax_cents
        if target is InvoiceStatus.ISSUED:
            if on is None:
                raise ValidationError("issuing an invoice requires an issued_on date")
            issued_on = parse_date("issued_on", on)
            args = (store, invoice_id, invoice.customer_id, issued_on, invoice.subtotal_cents)
            found = record_invoice_determination(*args)
            rate, tax_cents = found.rate_pct, found.tax_cents
            check_credit(store, invoice.customer_id, invoice.subtotal_cents + tax_cents)
            customer = get_customer(store, invoice.customer_id)
            due_on = issued_on + timedelta(days=customer.payment_terms_days)
        store.execute(
            "UPDATE invoices SET status = ?, issued_on = ?, due_on = ?,"
            " tax_rate_pct = ?, tax_cents = ? WHERE id = ?",
            (
                target.value,
                issued_on.isoformat() if issued_on else None,
                due_on.isoformat() if due_on else None,
                decimal_text(rate),
                tax_cents,
                invoice_id,
            ),
        )
        audit_change(store, actor, f"invoice.{target.value}", "invoice", invoice_id, invoice.number)
    return get_invoice(store, invoice_id)


def list_invoices(
    store: Store,
    *,
    status: InvoiceStatus | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Invoice]:
    status_value = status.value if status else None
    sql, params = page_sql(
        "SELECT i.id, i.customer_id, i.number, i.status, i.issued_on, i.due_on,"
        " i.tax_rate_pct, i.tax_cents, i.currency,"
        " COALESCE(SUM(l.amount_cents), 0) + i.tax_cents AS total_cents"
        " FROM invoices i LEFT JOIN invoice_lines l ON l.invoice_id = i.id"
        " WHERE (? IS NULL OR i.status = ?) GROUP BY i.id ORDER BY i.number",
        (status_value, status_value),
        page=(limit, offset),
    )
    rows = store.query_all(sql, params)
    if not rows:
        return []
    invoice_ids = [int(row["id"]) for row in rows]
    placeholders = ", ".join("?" for _ in invoice_ids)
    line_rows = store.query_all(
        f"""
        SELECT id, invoice_id, job_id, description, amount_cents, loan_id
        FROM invoice_lines
        WHERE invoice_id IN ({placeholders})
        ORDER BY invoice_id, id
        """,
        tuple(invoice_ids),
    )
    lines_by_invoice: dict[int, list[InvoiceLine]] = {}
    for row in line_rows:
        lines_by_invoice.setdefault(int(row["invoice_id"]), []).append(from_row(InvoiceLine, row))
    return [
        Invoice(
            id=int(row["id"]),
            customer_id=int(row["customer_id"]),
            number=str(row["number"]),
            status=InvoiceStatus(str(row["status"])),
            issued_on=date.fromisoformat(str(row["issued_on"])) if row["issued_on"] else None,
            total_cents=int(row["total_cents"]),
            lines=tuple(lines_by_invoice.get(int(row["id"]), [])),
            due_on=date.fromisoformat(str(row["due_on"])) if row["due_on"] else None,
            tax_rate_pct=Decimal(str(row["tax_rate_pct"])),
            tax_cents=int(row["tax_cents"]),
            currency=str(row["currency"]),
        )
        for row in rows
    ]
