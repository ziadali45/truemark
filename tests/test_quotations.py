"""Quotations: priced lines, expiry, acceptance into jobs."""

import pytest

from helpers import ACTOR, make_customer, make_instrument
from test_procedures import make_procedure
from truemark import quotations, quotations_accept, quotations_lines
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.jobs import get_job_by_code
from truemark.measurements import list_points
from truemark.procedures import add_procedure_point, set_procedure_price
from truemark.quotations import QuotationStatus
from truemark.store import Store


def make_quote(store: Store) -> quotations.Quotation:
    customer = make_customer(store)
    return quotations.create_quotation(
        store,
        actor=ACTOR,
        code="Q-100",
        customer_id=customer.id,
        issued_on="2026-12-01",
        valid_until="2026-12-31",
    )


def test_line_price_snapshots_procedure_price(store: Store) -> None:
    quote = make_quote(store)
    instrument = make_instrument(store, quote.customer_id)
    procedure = make_procedure(store)
    set_procedure_price(store, actor=ACTOR, procedure_id=procedure.id, price_cents=12500)
    line = quotations_lines.add_quote_line(
        store,
        actor=ACTOR,
        quotation_id=quote.id,
        instrument_id=instrument.id,
        procedure_id=procedure.id,
    )
    assert line.unit_price_cents == 12500
    set_procedure_price(store, actor=ACTOR, procedure_id=procedure.id, price_cents=15000)
    refreshed = quotations.get_quotation(store, quote.id)
    assert refreshed.total_cents == 12500
    assert refreshed.lines[0].unit_price_cents == 12500


def test_line_refusals(store: Store) -> None:
    quote = make_quote(store)
    other_customer = make_customer(store, code="OTHER")
    foreign = make_instrument(store, other_customer.id, code="CAL-9")
    with pytest.raises(ValidationError, match="does not belong"):
        quotations_lines.add_quote_line(
            store,
            actor=ACTOR,
            quotation_id=quote.id,
            instrument_id=foreign.id,
            unit_price_cents=100,
        )
    instrument = make_instrument(store, quote.customer_id)
    with pytest.raises(ValidationError, match="required without a procedure"):
        quotations_lines.add_quote_line(
            store, actor=ACTOR, quotation_id=quote.id, instrument_id=instrument.id
        )


def test_accept_creates_priced_jobs_with_points(store: Store) -> None:
    quote = make_quote(store)
    instrument = make_instrument(store, quote.customer_id)
    procedure = make_procedure(store)
    add_procedure_point(
        store,
        actor=ACTOR,
        procedure_id=procedure.id,
        label="25mm",
        nominal="25",
        unit="mm",
        tolerance_plus="0.02",
        tolerance_minus="0.02",
        uncertainty="0.004",
    )
    quotations_lines.add_quote_line(
        store,
        actor=ACTOR,
        quotation_id=quote.id,
        instrument_id=instrument.id,
        procedure_id=procedure.id,
        unit_price_cents=9900,
    )
    with pytest.raises(InvalidTransitionError, match="only sent"):
        quotations_accept.accept_quotation(
            store, actor=ACTOR, quotation_id=quote.id, received_on="2026-12-10"
        )
    quotations_accept.transition_quotation(
        store, actor=ACTOR, quotation_id=quote.id, target=QuotationStatus.SENT
    )
    result = quotations_accept.accept_quotation(
        store, actor=ACTOR, quotation_id=quote.id, received_on="2026-12-10"
    )
    assert result.job_codes == ("Q-100-1",)
    assert result.quotation.status is QuotationStatus.ACCEPTED
    job = get_job_by_code(store, "Q-100-1")
    assert job.price_cents == 9900
    assert job.procedure_id == procedure.id
    assert [point.label for point in list_points(store, job.id)] == ["25mm"]
    assert result.quotation.lines[0].job_id == job.id


def test_expiry_sweep_and_late_acceptance(store: Store) -> None:
    quote = make_quote(store)
    instrument = make_instrument(store, quote.customer_id)
    quotations_lines.add_quote_line(
        store,
        actor=ACTOR,
        quotation_id=quote.id,
        instrument_id=instrument.id,
        unit_price_cents=5000,
    )
    quotations_accept.transition_quotation(
        store, actor=ACTOR, quotation_id=quote.id, target=QuotationStatus.SENT
    )
    with pytest.raises(ConflictError, match="expired on"):
        quotations_accept.accept_quotation(
            store, actor=ACTOR, quotation_id=quote.id, received_on="2027-01-05"
        )
    assert quotations_accept.expire_quotations(store, actor=ACTOR, as_of="2026-12-31") == []
    assert quotations_accept.expire_quotations(store, actor=ACTOR, as_of="2027-01-01") == ["Q-100"]
    assert quotations.get_quotation(store, quote.id).status is QuotationStatus.EXPIRED
