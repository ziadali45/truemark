import pytest

from helpers import ACTOR, make_completed_job, make_customer, make_job, make_store
from truemark.billing import create_invoice
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.specs import InvoiceStatus
from truemark.store import Store


def _customer_id_of(store: Store, job_id: int) -> int:
    return get_instrument(store, get_job(store, job_id).instrument_id).customer_id


def test_invoice_total_is_sum_of_job_prices() -> None:
    store = make_store()
    job = make_completed_job(store)
    invoice = create_invoice(
        store,
        actor=ACTOR,
        customer_id=_customer_id_of(store, job.id),
        number="INV-1",
        job_ids=[job.id],
    )
    assert invoice.status is InvoiceStatus.DRAFT
    assert invoice.total_cents == 15000
    assert invoice.lines[0].description == "Calibration JOB-1"
    assert invoice.lines[0].amount_cents == 15000


def test_job_cannot_be_billed_twice() -> None:
    store = make_store()
    job = make_completed_job(store)
    customer_id = _customer_id_of(store, job.id)
    create_invoice(store, actor=ACTOR, customer_id=customer_id, number="INV-1", job_ids=[job.id])
    with pytest.raises(ConflictError, match="already billed"):
        create_invoice(
            store, actor=ACTOR, customer_id=customer_id, number="INV-2", job_ids=[job.id]
        )


def test_only_completed_jobs_of_that_customer() -> None:
    store = make_store()
    open_job = make_job(store)
    with pytest.raises(BlockedError, match="only completed"):
        create_invoice(
            store,
            actor=ACTOR,
            customer_id=_customer_id_of(store, open_job.id),
            number="INV-1",
            job_ids=[open_job.id],
        )
    done = make_completed_job(store, code="JOB-2")
    stranger = make_customer(store, "OTHER")
    with pytest.raises(BlockedError, match="different customer"):
        create_invoice(
            store, actor=ACTOR, customer_id=stranger.id, number="INV-2", job_ids=[done.id]
        )
    with pytest.raises(ValidationError, match="at least one job"):
        create_invoice(store, actor=ACTOR, customer_id=stranger.id, number="INV-3", job_ids=[])
