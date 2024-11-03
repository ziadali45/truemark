from datetime import date

import pytest

from helpers import ACTOR, make_completed_job, make_job, make_nonconformance
from truemark.billing import create_invoice, transition_invoice
from truemark.certificates import issue_certificate
from truemark.errors import DatabaseError, NotFoundError, ValidationError
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.reports import (
    certificate_register,
    customer_activity,
    due_forecast,
    instrument_history,
    invoice_aging,
    invoice_register,
    job_timeline,
    lab_summary,
    nonconformance_aging,
    promised_forecast,
    revenue_by_customer,
    revenue_by_period,
    standard_usage,
    technician_performance,
)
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


def test_lab_summary_missing_aggregate_row_is_typed_error(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "query_one", lambda *args, **kwargs: None)
    with pytest.raises(DatabaseError, match="lab summary query returned no row"):
        lab_summary(store, as_of=date(2026, 12, 20))


def _issue_invoice(store: Store, job_id: int, number: str, on: str, *, paid: bool) -> None:
    customer_id = get_instrument(store, get_job(store, job_id).instrument_id).customer_id
    invoice = create_invoice(
        store, actor=ACTOR, customer_id=customer_id, number=number, job_ids=[job_id]
    )
    transition_invoice(
        store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.ISSUED, on=on
    )
    if paid:
        transition_invoice(store, actor=ACTOR, invoice_id=invoice.id, target=InvoiceStatus.PAID)


def test_revenue_by_customer_and_period(store: Store) -> None:
    first = make_completed_job(store, code="JOB-1")
    second = make_completed_job(store, code="JOB-2")
    _issue_invoice(store, first.id, "INV-1", "2026-12-12", paid=True)
    _issue_invoice(store, second.id, "INV-2", "2027-01-05", paid=False)
    by_customer = revenue_by_customer(store, start=date(2026, 12, 1), end=date(2027, 1, 31))
    assert [(row.customer_code, row.revenue_cents) for row in by_customer] == [
        ("CUST-JOB-1", 15000),
        ("CUST-JOB-2", 15000),
    ]
    assert by_customer[0].paid_cents == 15000
    assert by_customer[1].outstanding_cents == 15000
    by_period = revenue_by_period(store, start=date(2026, 12, 1), end=date(2027, 1, 31))
    assert [(row.period, row.invoices, row.revenue_cents) for row in by_period] == [
        ("2026-12", 1, 15000),
        ("2027-01", 1, 15000),
    ]
    december = revenue_by_period(store, start=date(2026, 12, 1), end=date(2026, 12, 31))
    assert [row.period for row in december] == ["2026-12"]
    with pytest.raises(ValidationError):
        revenue_by_customer(store, start=date(2027, 1, 1), end=date(2026, 12, 1))


def test_technician_performance(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    rows = technician_performance(store)
    assert len(rows) == 1
    assert rows[0].code == "TECH-JOB-1"
    assert rows[0].completed_jobs == 1
    assert rows[0].average_turnaround_days == 9.0
    assert rows[0].certificates_pass == 1
    assert rows[0].pass_rate_percent == 100.0


def test_customer_activity(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    _issue_invoice(store, job.id, "INV-1", "2026-12-12", paid=False)
    rows = customer_activity(store, as_of=date(2026, 12, 20))
    assert len(rows) == 1
    assert rows[0].code == "CUST-JOB-1"
    assert rows[0].instruments == 1
    assert rows[0].overdue_instruments == 0
    assert rows[0].open_jobs == 0
    assert rows[0].completed_jobs == 1
    assert rows[0].certificates == 1
    assert rows[0].outstanding_cents == 15000
    later = customer_activity(store, as_of=date(2028, 6, 1))
    assert later[0].overdue_instruments == 1


def test_invoice_aging_buckets(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    _issue_invoice(store, job.id, "INV-1", "2026-12-12", paid=False)
    current = invoice_aging(store, as_of=date(2026, 12, 20))
    assert [(row.bucket, row.invoices, row.outstanding_cents) for row in current] == [
        ("current", 1, 15000),
        ("31_60", 0, 0),
        ("61_90", 0, 0),
        ("over_90", 0, 0),
    ]
    aged = invoice_aging(store, as_of=date(2027, 4, 1))
    assert aged[3].bucket == "over_90"
    assert aged[3].invoices == 1
    assert aged[3].outstanding_cents == 15000


def test_nonconformance_aging_levels(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    make_nonconformance(store, job.id, opened_on="2026-12-03")
    watch = nonconformance_aging(store, as_of=date(2026, 12, 8))
    assert [(row.code, row.age_days, row.level) for row in watch] == [("NC-1", 5, "watch")]
    assert watch[0].job_code == "JOB-1"
    stale = nonconformance_aging(store, as_of=date(2026, 12, 20))
    assert stale[0].level == "stale"
    overdue = nonconformance_aging(store, as_of=date(2027, 2, 1))
    assert overdue[0].age_days == 60
    assert overdue[0].level == "overdue"


def test_standard_usage(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    rows = standard_usage(store)
    assert len(rows) == 1
    assert rows[0].code == "STD-JOB-1"
    assert rows[0].jobs == 1
    assert rows[0].open_jobs == 0
    assert rows[0].completed_jobs == 1
    assert rows[0].certificates == 1
    assert rows[0].last_used_on == date(2026, 12, 1)
    assert rows[0].expires_on == date(2027, 6, 30)


def test_due_forecast_periods_and_validation(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    rows = due_forecast(store, as_of=date(2027, 1, 1), months=12)
    assert [(row.period, row.instruments, row.customers, row.overdue) for row in rows] == [
        ("2027-12", 1, 1, 0)
    ]
    assert due_forecast(store, as_of=date(2027, 1, 1), months=6) == []
    overdue = due_forecast(store, as_of=date(2028, 1, 1), months=12)
    assert [(row.period, row.overdue) for row in overdue] == [("overdue", 1)]
    with pytest.raises(ValidationError):
        due_forecast(store, as_of=date(2027, 1, 1), months=0)
    with pytest.raises(ValidationError):
        due_forecast(store, as_of=date(2027, 1, 1), months=37)


def test_instrument_history_timeline(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    instrument_id = get_job(store, job.id).instrument_id
    rows = instrument_history(store, instrument_id=instrument_id)
    assert len(rows) == 1
    assert rows[0].job_code == "JOB-1"
    assert rows[0].status == "completed"
    assert rows[0].certificate_number == "CERT-1"
    assert rows[0].certificate_result == "pass"
    assert rows[0].price_cents == 15000
    with pytest.raises(NotFoundError, match="instrument not found: 999"):
        instrument_history(store, instrument_id=999)


def test_job_timeline_replays_audit(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    rows = job_timeline(store, job_id=job.id)
    actions = [row.action for row in rows]
    assert actions[0] == "job.create"
    assert "certificate.issue" in actions
    assert all(row.actor for row in rows)
    with pytest.raises(NotFoundError, match="job not found: 999"):
        job_timeline(store, job_id=999)


def test_certificate_register_range_and_result_filter(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    issue_certificate(store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11")
    rows = certificate_register(store, start=date(2026, 12, 1), end=date(2026, 12, 31))
    assert len(rows) == 1
    assert rows[0].number == "CERT-1"
    assert rows[0].job_code == "JOB-1"
    assert rows[0].result == "pass"
    assert rows[0].customer_code == "CUST-JOB-1"
    assert certificate_register(store, start=date(2027, 1, 1), end=date(2027, 1, 31)) == []
    failed = certificate_register(
        store, start=date(2026, 12, 1), end=date(2026, 12, 31), result="fail"
    )
    assert failed == []
    with pytest.raises(ValidationError):
        certificate_register(store, start=date(2026, 12, 1), end=date(2026, 12, 31), result="bogus")
    with pytest.raises(ValidationError):
        certificate_register(store, start=date(2027, 1, 1), end=date(2026, 12, 1))


def test_invoice_register_status_and_age(store: Store) -> None:
    job = make_completed_job(store, code="JOB-1")
    _issue_invoice(store, job.id, "INV-1", "2026-12-12", paid=False)
    rows = invoice_register(store, as_of=date(2026, 12, 20))
    assert len(rows) == 1
    assert rows[0].number == "INV-1"
    assert rows[0].status == "issued"
    assert rows[0].customer_code == "CUST-JOB-1"
    assert rows[0].lines == 1
    assert rows[0].jobs == 1
    assert rows[0].total_cents == 15000
    assert rows[0].age_days == 8
    assert invoice_register(store, as_of=date(2026, 12, 20), status="paid") == []
    with pytest.raises(ValidationError):
        invoice_register(store, as_of=date(2026, 12, 20), status="bogus")


def test_promised_forecast_weeks_and_validation(store: Store) -> None:
    make_job(store, code="JOB-1")
    rows = promised_forecast(store, as_of=date(2026, 12, 1), weeks=8)
    assert len(rows) == 1
    assert rows[0].jobs == 1
    assert rows[0].customers == 1
    assert rows[0].value_cents == 15000
    assert rows[0].period.startswith("2026-W")
    overdue = promised_forecast(store, as_of=date(2027, 1, 1), weeks=8)
    assert [(row.period, row.jobs) for row in overdue] == [("overdue", 1)]
    with pytest.raises(ValidationError):
        promised_forecast(store, as_of=date(2026, 12, 1), weeks=0)
    with pytest.raises(ValidationError):
        promised_forecast(store, as_of=date(2026, 12, 1), weeks=27)
