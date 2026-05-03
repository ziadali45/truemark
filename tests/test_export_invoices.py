from helpers import ACTOR, make_invoice
from truemark.billing import transition_invoice
from truemark.export_entities import export_invoices
from truemark.specs import CalibrationJob, InvoiceStatus
from truemark.store import Store


def test_export_invoices_one_row_per_line(store: Store, completed_job: CalibrationJob) -> None:
    invoice = make_invoice(store, completed_job.id, number="INV-1")
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.ISSUED, on="2026-12-12"
    )
    result = export_invoices(store)
    lines = result.content.splitlines()
    assert lines[1] == "INV-1,CUST-JOB-1,issued,2026-12-12,JOB-1,Calibration JOB-1,15000"
