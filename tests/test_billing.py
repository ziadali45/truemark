import pytest

from helpers import ACTOR, make_completed_job, make_customer
from truemark import errors
from truemark.billing import create_invoice, list_invoices, transition_invoice
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.specs import CalibrationJob, InvoiceStatus
from truemark.store import Store


def _customer_id_of(store: Store, job_id: int) -> int:
    return get_instrument(store, get_job(store, job_id).instrument_id).customer_id


def _invoice(store: Store, job_id: int, number: str = "INV-1", customer_id: int | None = None):
    """Invoice for one job, billed to its own customer unless stated."""
    owner = _customer_id_of(store, job_id) if customer_id is None else customer_id
    return create_invoice(store, actor=ACTOR, customer_id=owner, number=number, job_ids=[job_id])


def test_invoice_total_is_sum_of_job_prices(store: Store, completed_job: CalibrationJob) -> None:
    invoice = _invoice(store, completed_job.id)
    assert invoice.status is InvoiceStatus.DRAFT
    assert invoice.total_cents == 15000
    assert invoice.lines[0].description == "Calibration JOB-1"
    assert invoice.lines[0].amount_cents == 15000


def test_job_cannot_be_billed_twice(store: Store, completed_job: CalibrationJob) -> None:
    _invoice(store, completed_job.id)
    with pytest.raises(errors.ConflictError, match="already billed"):
        _invoice(store, completed_job.id, number="INV-2")


def test_only_completed_jobs_of_that_customer(store: Store, job: CalibrationJob) -> None:
    with pytest.raises(errors.BlockedError, match="only completed"):
        _invoice(store, job.id)
    done = make_completed_job(store, code="JOB-2")
    stranger = make_customer(store, "OTHER")
    with pytest.raises(errors.BlockedError, match="different customer"):
        _invoice(store, done.id, number="INV-2", customer_id=stranger.id)
    with pytest.raises(errors.ValidationError, match="at least one job"):
        create_invoice(store, actor=ACTOR, customer_id=stranger.id, number="INV-3", job_ids=[])


def test_invoice_lifecycle(store: Store, completed_job: CalibrationJob) -> None:
    invoice = _invoice(store, completed_job.id)
    with pytest.raises(errors.InvalidTransitionError):
        transition_invoice(store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.PAID)
    with pytest.raises(errors.ValidationError, match="issued_on"):
        transition_invoice(store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.ISSUED)
    issued = transition_invoice(
        store,
        actor=ACTOR,
        invoice_id=invoice.id,
        target=InvoiceStatus.ISSUED,
        on="2026-12-12",
    )
    assert issued.issued_on is not None
    assert issued.issued_on.isoformat() == "2026-12-12"
    paid = transition_invoice(store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.PAID)
    assert paid.status is InvoiceStatus.PAID
    assert [i.number for i in list_invoices(store, status=InvoiceStatus.PAID)] == ["INV-1"]
    assert list_invoices(store, status=InvoiceStatus.DRAFT) == []
    with pytest.raises(errors.InvalidTransitionError):
        transition_invoice(store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.VOID)
