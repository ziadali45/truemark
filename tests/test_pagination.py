import pytest

from helpers import (
    ACTOR,
    make_completed_job,
    make_customer,
    make_job,
    make_standard,
    make_technician,
)
from truemark.billing import create_invoice, list_invoices
from truemark.certificates import issue_certificate, list_certificates
from truemark.customers import list_customers
from truemark.errors import ValidationError
from truemark.instruments import get_instrument, list_instruments
from truemark.jobs import get_job, list_jobs
from truemark.nonconformances import list_nonconformances, open_nonconformance
from truemark.procedures import create_procedure, list_procedures
from truemark.specs import Severity
from truemark.standards import list_standards
from truemark.store import Store
from truemark.technicians import list_technicians


def test_customer_pages_are_exhaustive_and_disjoint(store: Store) -> None:
    codes = [f"C{index:02d}" for index in range(25)]
    for code in codes:
        make_customer(store, code)
    seen: list[str] = []
    offset = 0
    while True:
        page = list_customers(store, limit=10, offset=offset)
        if not page:
            break
        seen.extend(customer.code for customer in page)
        offset += len(page)
    assert seen == codes
    assert list_customers(store, limit=10, offset=25) == []
    assert [c.code for c in list_customers(store, offset=23)] == ["C23", "C24"]


def test_page_validation_refuses_bad_sizes(store: Store) -> None:
    make_customer(store)
    for limit, offset in ((0, 0), (-1, 0), (501, 0), (10, -1)):
        with pytest.raises(ValidationError):
            list_customers(store, limit=limit, offset=offset)


def test_technician_and_standard_pages(store: Store) -> None:
    for index in range(3):
        make_technician(store, code=f"T{index}")
        make_standard(store, code=f"STD-{index}")
    assert [t.code for t in list_technicians(store, limit=2, offset=2)] == ["T2"]
    assert [s.code for s in list_standards(store, limit=2)] == ["STD-0", "STD-1"]
    assert [s.code for s in list_standards(store, limit=2, offset=2)] == ["STD-2"]


def test_job_instrument_certificate_pages(store: Store) -> None:
    first = make_completed_job(store, code="JOB-1")
    make_job(store, code="JOB-2")
    issue_certificate(store, actor=ACTOR, job_id=first.id, number="CERT-1", issued_on="2026-12-11")
    assert [job.code for job in list_jobs(store, limit=1)] == ["JOB-1"]
    assert [job.code for job in list_jobs(store, limit=1, offset=1)] == ["JOB-2"]
    assert len(list_instruments(store, limit=1, offset=1)) == 1
    assert [cert.number for cert in list_certificates(store, limit=1)] == ["CERT-1"]
    assert list_certificates(store, limit=1, offset=1) == []


def test_invoice_procedure_nonconformance_pages(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    customer_id = get_instrument(store, get_job(store, job.id).instrument_id).customer_id
    create_invoice(store, actor=ACTOR, customer_id=customer_id, number="INV-1", job_ids=[job.id])
    other = make_completed_job(store, code="JOB-2")
    other_customer = get_instrument(store, get_job(store, other.id).instrument_id).customer_id
    create_invoice(
        store, actor=ACTOR, customer_id=other_customer, number="INV-2", job_ids=[other.id]
    )
    page = list_invoices(store, limit=1, offset=1)
    assert [invoice.number for invoice in page] == ["INV-2"]
    assert page[0].lines[0].description == "Calibration JOB-2"
    for index in range(2):
        create_procedure(
            store,
            actor=ACTOR,
            code=f"PROC-{index}",
            name=f"Procedure {index}",
            instrument_type="caliper",
            required_competency=2,
        )
        open_nonconformance(
            store,
            actor=ACTOR,
            job_id=job.id,
            code=f"NC-{index}",
            severity=Severity.MINOR,
            description="Label smudged",
            opened_on="2026-12-03",
        )
    assert [p.code for p in list_procedures(store, limit=1, offset=1)] == ["PROC-1"]
    assert [nc.code for nc in list_nonconformances(store, limit=1, offset=1)] == ["NC-1"]
