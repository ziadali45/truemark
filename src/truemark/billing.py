"""Billing: invoices over completed jobs, amounts in integer USD cents.

A job may appear on at most one invoice line ever (unique constraint), so
double-billing is impossible even if two invoices are drafted concurrently;
the check-then-write also runs inside ``BEGIN IMMEDIATE``.
"""

import json
from datetime import date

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
from truemark.records import audit_created, page_clause, require_row
from truemark.specs import Invoice, InvoiceLine, InvoiceStatus, JobStatus
from truemark.store import Store
from truemark.validation import require_actor, require_code


def _lines_for(store: Store, invoice_id: int) -> tuple[InvoiceLine, ...]:
    rows = store.query_all(
        "SELECT id, invoice_id, job_id, description, amount_cents FROM invoice_lines"
        " WHERE invoice_id = ? ORDER BY id",
        (invoice_id,),
    )
    return tuple(
        InvoiceLine(
            id=int(row["id"]),
            invoice_id=int(row["invoice_id"]),
            job_id=int(row["job_id"]),
            description=str(row["description"]),
            amount_cents=int(row["amount_cents"]),
        )
        for row in rows
    )


def get_invoice(store: Store, invoice_id: int) -> Invoice:
    row = require_row(
        store,
        "SELECT id, customer_id, number, status, issued_on FROM invoices WHERE id = ?",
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
        total_cents=sum(line.amount_cents for line in lines),
        lines=lines,
    )


def create_invoice(
    store: Store, *, actor: str, customer_id: int, number: str, job_ids: list[int]
) -> Invoice:
    actor = require_actor(actor)
    number = require_code("number", number)
    if not job_ids:
        raise ValidationError("invoice requires at least one job")
    if len(set(job_ids)) != len(job_ids):
        raise ValidationError("invoice job list contains duplicates")
    with store.transaction():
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
        invoice_id = store.insert(
            "INSERT INTO invoices (customer_id, number) VALUES (?, ?)",
            (customer_id, number),
        )
        for job in jobs:
            store.insert(
                "INSERT INTO invoice_lines (invoice_id, job_id, description, amount_cents)"
                " VALUES (?, ?, ?, ?)",
                (invoice_id, job.id, f"Calibration {job.code}", job.price_cents),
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
    actor = require_actor(actor)
    with store.transaction():
        invoice = get_invoice(store, invoice_id)
        if target not in INVOICE_TRANSITIONS[invoice.status]:
            raise InvalidTransitionError(
                f"invoice {invoice.number} cannot move from {invoice.status.value} "
                f"to {target.value}"
            )
        issued_on = invoice.issued_on
        if target is InvoiceStatus.ISSUED:
            if on is None:
                raise ValidationError("issuing an invoice requires an issued_on date")
            issued_on = parse_date("issued_on", on)
        store.execute(
            "UPDATE invoices SET status = ?, issued_on = ? WHERE id = ?",
            (
                target.value,
                issued_on.isoformat() if issued_on else None,
                invoice_id,
            ),
        )
        store.audit(
            actor=actor,
            action=f"invoice.{target.value}",
            entity_type="invoice",
            entity_id=invoice_id,
            detail=invoice.number,
        )
    return get_invoice(store, invoice_id)


def list_invoices(
    store: Store,
    *,
    status: InvoiceStatus | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Invoice]:
    clause, page_params = page_clause(limit, offset)
    status_value = status.value if status else None
    rows = store.query_all(
        f"""
        SELECT i.id, i.customer_id, i.number, i.status, i.issued_on,
               COALESCE(SUM(l.amount_cents), 0) AS total_cents
        FROM invoices i
        LEFT JOIN invoice_lines l ON l.invoice_id = i.id
        WHERE (? IS NULL OR i.status = ?)
        GROUP BY i.id
        ORDER BY i.number{clause}
        """,
        (status_value, status_value, *page_params),
    )
    if not rows:
        return []
    invoice_ids = [int(row["id"]) for row in rows]
    placeholders = ", ".join("?" for _ in invoice_ids)
    line_rows = store.query_all(
        f"""
        SELECT id, invoice_id, job_id, description, amount_cents
        FROM invoice_lines
        WHERE invoice_id IN ({placeholders})
        ORDER BY invoice_id, id
        """,
        tuple(invoice_ids),
    )
    lines_by_invoice: dict[int, list[InvoiceLine]] = {}
    for row in line_rows:
        lines_by_invoice.setdefault(int(row["invoice_id"]), []).append(
            InvoiceLine(
                id=int(row["id"]),
                invoice_id=int(row["invoice_id"]),
                job_id=int(row["job_id"]),
                description=str(row["description"]),
                amount_cents=int(row["amount_cents"]),
            )
        )
    return [
        Invoice(
            id=int(row["id"]),
            customer_id=int(row["customer_id"]),
            number=str(row["number"]),
            status=InvoiceStatus(str(row["status"])),
            issued_on=date.fromisoformat(str(row["issued_on"])) if row["issued_on"] else None,
            total_cents=int(row["total_cents"]),
            lines=tuple(lines_by_invoice.get(int(row["id"]), [])),
        )
        for row in rows
    ]
