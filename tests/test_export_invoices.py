from helpers import ACTOR, make_completed_job
from truemark.billing import create_invoice, transition_invoice
from truemark.export_entities import export_invoices
from truemark.instruments import get_instrument
from truemark.specs import InvoiceStatus
from truemark.store import Store


def test_export_invoices_one_row_per_line() -> None:
    with Store.open(":memory:") as store:
        job = make_completed_job(store)
        customer_id = get_instrument(store, job.instrument_id).customer_id
        invoice = create_invoice(
            store, actor=ACTOR, customer_id=customer_id, number="INV-1", job_ids=[job.id]
        )
        transition_invoice(
            store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.ISSUED, on="2026-12-12"
        )
        result = export_invoices(store)
    lines = result.content.splitlines()
    assert lines[1] == "INV-1,CUST-JOB-1,issued,2026-12-12,JOB-1,Calibration JOB-1,15000"
