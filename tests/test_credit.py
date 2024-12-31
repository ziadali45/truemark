"""Customer credit limits and payment terms."""

from datetime import date

import pytest

from helpers import ACTOR, make_completed_job
from truemark.billing import create_invoice, transition_invoice
from truemark.credit import credit_exposure_report, customer_exposure_cents, set_credit_terms
from truemark.errors import BlockedError
from truemark.specs import InvoiceStatus
from truemark.store import Store


def draft_invoice(store: Store, number: str) -> tuple[int, int]:
    job = make_completed_job(store, code=f"JOB-{number}")
    row = store.query_one("SELECT customer_id FROM instruments WHERE id = ?", (job.instrument_id,))
    assert row is not None
    customer_id = int(row["customer_id"])
    invoice = create_invoice(
        store, actor=ACTOR, customer_id=customer_id, number=number, job_ids=[job.id]
    )
    return customer_id, invoice.id


def test_credit_limit_blocks_issue_and_stamps_due_date(store: Store) -> None:
    customer_id, invoice_id = draft_invoice(store, "INV-1")
    set_credit_terms(
        store,
        actor=ACTOR,
        customer_id=customer_id,
        credit_limit_cents=10000,
        payment_terms_days=14,
    )
    with pytest.raises(BlockedError):
        transition_invoice(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            target=InvoiceStatus.ISSUED,
            on="2026-12-01",
        )
    set_credit_terms(
        store,
        actor=ACTOR,
        customer_id=customer_id,
        credit_limit_cents=20000,
        payment_terms_days=14,
    )
    issued = transition_invoice(
        store,
        actor=ACTOR,
        invoice_id=invoice_id,
        target=InvoiceStatus.ISSUED,
        on="2026-12-01",
    )
    assert issued.due_on == date(2026, 12, 15)
    assert customer_exposure_cents(store, customer_id) == issued.total_cents
    report = credit_exposure_report(store)
    assert len(report) == 1
    assert report[0].headroom_cents == 20000 - issued.total_cents
    assert report[0].utilisation_pct is not None
