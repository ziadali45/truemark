from datetime import date

from helpers import ACTOR, make_completed_job
from truemark.billing import create_invoice, transition_invoice
from truemark.certificates import issue_certificate
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.reports import lab_summary
from truemark.specs import InvoiceStatus
from truemark.store import Store


def test_lab_summary_exact_numbers(store: Store) -> None:
    job = make_completed_job(store)
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    customer_id = get_instrument(store, get_job(store, job.id).instrument_id).customer_id
    invoice = create_invoice(
        store, actor=ACTOR, customer_id=customer_id, number="INV-1", job_ids=[job.id]
    )
    transition_invoice(
        store,
        actor=ACTOR,
        invoice_id=invoice.id,
        target=InvoiceStatus.ISSUED,
        on="2026-12-12",
    )
    summary = lab_summary(store, as_of=date(2026, 12, 20))
    assert summary.customers == 1
    assert summary.active_instruments == 1
    assert summary.overdue_instruments == 0
    assert summary.open_jobs == 0
    assert summary.completed_jobs == 1
    assert summary.open_nonconformances == 0
    assert summary.certificates_issued == 1
    assert summary.outstanding_cents == 15000
    assert summary.paid_cents == 0
    # Received 2026-12-01, completed 2026-12-10.
    assert summary.average_turnaround_days == 9.0
    assert summary.fastest_turnaround_days == 9
    assert summary.slowest_turnaround_days == 9
    assert summary.certificates_pass == 1
    assert summary.certificates_fail == 0
    assert summary.certificates_indeterminate == 0
    assert summary.pass_rate_percent == 100.0
    later = lab_summary(store, as_of=date(2028, 1, 1))
    assert later.overdue_instruments == 1


def test_empty_lab_summary_has_no_rates(store: Store) -> None:
    summary = lab_summary(store, as_of=date(2026, 12, 20))
    assert summary.average_turnaround_days is None
    assert summary.fastest_turnaround_days is None
    assert summary.slowest_turnaround_days is None
    assert summary.pass_rate_percent is None
