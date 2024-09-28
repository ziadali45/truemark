"""Billing: invoices over completed jobs, amounts in integer USD cents.

A job may appear on at most one invoice line ever (unique constraint), so
double-billing is impossible even if two invoices are drafted concurrently;
the check-then-write also runs inside ``BEGIN IMMEDIATE``.
"""

import json
from datetime import date

from truemark.customers import get_customer
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.instruments import get_instrument
from truemark.jobs import get_job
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
    row = store.query_one(
        "SELECT id, customer_id, number, status, issued_on FROM invoices WHERE id = ?",
        (invoice_id,),
    )
    if row is None:
        raise NotFoundError(f"invoice not found: {invoice_id}")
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
        store.audit(
            actor=actor,
            action="invoice.create",
            entity_type="invoice",
            entity_id=invoice_id,
            detail=number,
        )
    return get_invoice(store, invoice_id)
