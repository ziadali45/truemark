from helpers import ACTOR
from truemark.billing import create_invoice, transition_invoice
from truemark.export_entities import export_invoices
from truemark.instruments import get_instrument
from truemark.specs import CalibrationJob, InvoiceStatus
from truemark.store import Store


def test_export_invoices_one_row_per_line(store: Store, completed_job: CalibrationJob) -> None:
    customer_id = get_instrument(store, completed_job.instrument_id).customer_id
    invoice = create_invoice(
        store,
        actor=ACTOR,
        customer_id=customer_id,
        number="INV-1",
        job_ids=[completed_job.id],
    )
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.ISSUED, on="2026-12-12"
    )
    result = export_invoices(store)
    lines = result.content.splitlines()
    assert lines[1] == "INV-1,CUST-JOB-1,issued,2026-12-12,JOB-1,Calibration JOB-1,15000"
