"""Jurisdiction rates, exemption certificates and determinations."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from helpers import ACTOR, make_customer
from test_credit import draft_invoice
from truemark.billing import transition_invoice
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.specs import InvoiceStatus
from truemark.store import Store
from truemark.tax import set_tax_rate
from truemark.tax_jurisdictions import (
    add_rate_period,
    create_jurisdiction,
    customer_tax_profile,
    invoice_determination,
    list_jurisdictions,
    list_rate_periods,
    resolve_tax,
    set_customer_tax_profile,
    set_jurisdiction_active,
    tax_report_by_jurisdiction,
)


def _period(store: Store, jur: int, kind: str, rate: str, frm: str, to: str | None = None) -> Any:
    fields = {"actor": ACTOR, "jurisdiction_id": jur, "kind": kind, "rate_pct": rate}
    return add_rate_period(store, effective_from=frm, effective_to=to, **fields)


def _profile(store: Store, customer_id: int, jur_id: int, **extra: Any) -> Any:
    fields = {"actor": ACTOR, "customer_id": customer_id, "jurisdiction_id": jur_id, **extra}
    return set_customer_tax_profile(store, **fields)


def _jurisdiction(store: Store) -> int:
    jur = create_jurisdiction(store, actor=ACTOR, code="EG-CAI", name="Cairo governorate")
    _period(store, jur.id, "standard", "14", "2026-01-01", "2026-12-31")
    _period(store, jur.id, "standard", "15", "2027-01-01")
    _period(store, jur.id, "reduced", "5", "2026-01-01")
    return jur.id


def test_rate_periods_refuse_overlap_and_bad_rates(store: Store) -> None:
    jur_id = _jurisdiction(store)
    with pytest.raises(ConflictError, match="overlaps"):
        _period(store, jur_id, "standard", "9", "2026-06-01", "2026-06-30")
    with pytest.raises(ValidationError, match="zero rate"):
        _period(store, jur_id, "zero", "3", "2026-01-01")
    with pytest.raises(ValidationError, match="positive rate"):
        _period(store, jur_id, "reduced", "0", "2028-01-01")
    with pytest.raises(ValidationError, match="between 0 and 100"):
        _period(store, jur_id, "reduced", "101", "2028-01-01")
    with pytest.raises(ValidationError, match="effective_to"):
        _period(store, jur_id, "reduced", "4", "2028-02-01", "2028-01-01")
    periods = list_rate_periods(store, jur_id, kind="standard")
    assert [(p.rate_pct, p.effective_from) for p in periods] == [
        (Decimal("14"), date(2026, 1, 1)),
        (Decimal("15"), date(2027, 1, 1)),
    ]
    assert [j.code for j in list_jurisdictions(store, active_only=True)] == ["EG-CAI"]


def test_resolution_precedence_and_exemption_expiry(store: Store) -> None:
    set_tax_rate(store, actor=ACTOR, rate_pct="20")
    customer = make_customer(store)
    plain = resolve_tax(store, customer.id, on=date(2026, 6, 1), subtotal_cents=10000)
    assert (plain.source, plain.rate_pct, plain.tax_cents) == ("lab_default", Decimal("20"), 2000)
    jur_id = _jurisdiction(store)
    _profile(store, customer.id, jur_id, rate_kind="reduced")
    reduced = resolve_tax(store, customer.id, on=date(2026, 6, 1), subtotal_cents=10000)
    assert (reduced.source, reduced.kind, reduced.tax_cents) == ("jurisdiction", "reduced", 500)
    _profile(store, customer.id, jur_id, exemption_ref="EX-77", exemption_expires_on="2026-12-31")
    exempt = resolve_tax(store, customer.id, on=date(2026, 12, 31), subtotal_cents=10000)
    assert (exempt.source, exempt.rate_pct, exempt.tax_cents) == ("exemption", Decimal(0), 0)
    assert "EX-77" in exempt.reason and not exempt.exemption_expired
    expired = resolve_tax(store, customer.id, on=date(2027, 1, 15), subtotal_cents=10000)
    assert (expired.kind, expired.rate_pct, expired.tax_cents) == ("standard", Decimal("15"), 1500)
    assert expired.exemption_expired and "expired" in expired.reason
    profile = customer_tax_profile(store, customer.id)
    assert profile is not None and profile.exemption_ref == "EX-77"


def test_profile_validation_and_missing_period_block(store: Store) -> None:
    customer, jur_id = make_customer(store), _jurisdiction(store)
    with pytest.raises(ValidationError, match="requires an exemption_ref"):
        _profile(store, customer.id, jur_id, exemption_expires_on="2027-01-01")
    _profile(store, customer.id, jur_id, rate_kind="zero")
    with pytest.raises(BlockedError, match="no zero tax rate"):
        resolve_tax(store, customer.id, on=date(2026, 6, 1))
    with pytest.raises(ValidationError, match="subtotal"):
        resolve_tax(store, customer.id, on=date(2026, 6, 1), subtotal_cents=-1)
    set_jurisdiction_active(store, actor=ACTOR, jurisdiction_id=jur_id, active=False)
    other = make_customer(store, code="OTHER")
    with pytest.raises(BlockedError, match="inactive"):
        _profile(store, other.id, jur_id)
    assert list_jurisdictions(store, active_only=True) == []
    set_jurisdiction_active(store, actor=ACTOR, jurisdiction_id=jur_id, active=True)


def test_issue_snapshots_determination_and_report(store: Store) -> None:
    set_tax_rate(store, actor=ACTOR, rate_pct="20")
    customer_id, invoice_id = draft_invoice(store, "INV-J1")
    jur_id = _jurisdiction(store)
    _profile(store, customer_id, jur_id, exemption_ref="EX-9", exemption_expires_on="2026-06-30")
    fields = {"actor": ACTOR, "invoice_id": invoice_id, "target": InvoiceStatus.ISSUED}
    issued = transition_invoice(store, on="2026-12-01", **fields)
    assert (issued.tax_rate_pct, issued.tax_cents) == (Decimal("14"), 2100)
    found = invoice_determination(store, invoice_id)
    assert found is not None and found.exemption_expired and found.jurisdiction_code == "EG-CAI"
    rows = tax_report_by_jurisdiction(store, start="2026-12-01", end="2026-12-31")
    assert [(r.jurisdiction_code, r.period, r.tax_cents, r.expired_certificates) for r in rows] == [
        ("EG-CAI", "2026-12", 2100, 1)
    ]
    with pytest.raises(ValidationError, match="to must not"):
        tax_report_by_jurisdiction(store, start="2027-01-01", end="2026-01-01")
    assert invoice_determination(store, 9999) is None
