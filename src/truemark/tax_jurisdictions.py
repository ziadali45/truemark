"""Tax jurisdictions, dated rate periods and customer tax profiles.

Precedence at invoice issue: a valid exemption certificate (zero
tax), then the covering rate period for the profile's jurisdiction
and kind, then the lab-wide ``tax_rate_pct`` for profile-less
customers. No covering period blocks issuing; an expired
certificate uses the standard period and is flagged.
"""

from datetime import date as _date
from decimal import Decimal
from typing import NamedTuple

from truemark import records, validation
from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.tax import compute_tax_cents, tax_rate

RATE_KINDS = ("standard", "reduced", "zero", "exempt")
_JUR = "id, code, name, active, created_by, note"
_PERIOD = "id, jurisdiction_id, kind, rate_pct, effective_from, effective_to, created_by, note"
_PROFILE = (
    "id, customer_id, jurisdiction_id, rate_kind, exemption_ref, exemption_expires_on,"
    " updated_by, note"
)


class TaxJurisdiction(NamedTuple):
    id: int
    code: str
    name: str
    active: bool
    created_by: str
    note: str


class TaxRatePeriod(NamedTuple):
    id: int
    jurisdiction_id: int
    kind: str
    rate_pct: Decimal
    effective_from: _date
    effective_to: _date | None
    created_by: str
    note: str


class CustomerTaxProfile(NamedTuple):
    id: int
    customer_id: int
    jurisdiction_id: int
    rate_kind: str
    exemption_ref: str
    exemption_expires_on: _date | None
    updated_by: str
    note: str


def create_jurisdiction(
    store: Store, *, actor: str, code: str, name: str, note: str | None = None
) -> TaxJurisdiction:
    cleaned = validation.require_code("code", code)
    label = validation.require_text("name", name)
    fields = {"name": label, "created_by": actor, "note": validation.optional_text("note", note)}
    with store.mutation(actor) as actor:
        args = (store, actor, "tax_jurisdictions", "tax jurisdiction", "tax_jurisdiction")
        jur_id = records.create_coded(*args, cleaned, fields)
    return get_jurisdiction(store, jur_id)


def get_jurisdiction(store: Store, jurisdiction_id: int) -> TaxJurisdiction:
    return records.get_record(
        store, TaxJurisdiction, "tax_jurisdictions", _JUR, jurisdiction_id, "tax jurisdiction"
    )


def list_jurisdictions(
    store: Store, *, active_only: bool = False, limit: int | None = None, offset: int = 0
) -> list[TaxJurisdiction]:
    filters = [("active", 1 if active_only else None)]
    return records.list_filtered(
        store, TaxJurisdiction, "tax_jurisdictions", _JUR, filters, "code", (limit, offset)
    )


def add_rate_period(
    store: Store,
    *,
    actor: str,
    jurisdiction_id: int,
    kind: str,
    rate_pct: str,
    effective_from: str,
    effective_to: str | None = None,
    note: str | None = None,
) -> TaxRatePeriod:
    """Add a dated rate; same jurisdiction+kind periods never overlap."""
    kind = validation.require_choice("kind", kind, RATE_KINDS)
    rate = validation.parse_decimal("rate_pct", rate_pct)
    if not 0 <= rate <= 100:
        raise ValidationError("rate_pct must be between 0 and 100")
    if kind in ("zero", "exempt") and rate != 0:
        raise ValidationError(f"{kind} rate periods must carry a zero rate")
    if kind in ("standard", "reduced") and rate == 0:
        raise ValidationError(f"{kind} rate periods need a positive rate; use the zero kind")
    starts = parse_date("effective_from", effective_from)
    ends = parse_date("effective_to", effective_to) if effective_to else None
    if ends is not None and ends < starts:
        raise ValidationError("effective_to must not be before effective_from")
    with store.mutation(actor) as actor:
        jur = get_jurisdiction(store, jurisdiction_id)
        clash = store.query_one(
            "SELECT effective_from FROM tax_rate_periods WHERE jurisdiction_id = ? AND kind = ?"
            " AND effective_from <= COALESCE(?, '9999-12-31')"
            " AND COALESCE(effective_to, '9999-12-31') >= ?",
            (jurisdiction_id, kind, ends.isoformat() if ends else None, starts.isoformat()),
        )
        if clash is not None:
            raise ConflictError(
                f"{jur.code} {kind} rate from {clash['effective_from']} overlaps this period"
            )
        period_id = records.insert_fields(
            store,
            "tax_rate_periods",
            {
                "jurisdiction_id": jurisdiction_id,
                "kind": kind,
                "rate_pct": validation.decimal_text(rate),
                "effective_from": starts.isoformat(),
                "effective_to": ends.isoformat() if ends else None,
                "created_by": actor,
                "note": validation.optional_text("note", note),
            },
        )
        detail = f"{jur.code} {kind} {rate}% from {starts}"
        records.audit_change(
            store, actor, "tax_rate_period.create", "tax_jurisdiction", jurisdiction_id, detail
        )
    return records.get_record(
        store, TaxRatePeriod, "tax_rate_periods", _PERIOD, period_id, "tax rate period"
    )


def list_rate_periods(
    store: Store, jurisdiction_id: int, *, kind: str | None = None
) -> list[TaxRatePeriod]:
    get_jurisdiction(store, jurisdiction_id)
    if kind is not None:
        validation.require_choice("kind", kind, RATE_KINDS)
    filters = [("jurisdiction_id", jurisdiction_id), ("kind", kind)]
    return records.list_filtered(
        store, TaxRatePeriod, "tax_rate_periods", _PERIOD, filters, "kind, effective_from"
    )


def set_customer_tax_profile(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    jurisdiction_id: int,
    rate_kind: str = "standard",
    exemption_ref: str | None = None,
    exemption_expires_on: str | None = None,
    note: str | None = None,
) -> CustomerTaxProfile:
    """Create or replace a customer's jurisdiction assignment."""
    kind = validation.require_choice("rate_kind", rate_kind, RATE_KINDS)
    ref = validation.optional_text("exemption_ref", exemption_ref, max_length=120)
    expiry = parse_date("expiry", exemption_expires_on) if exemption_expires_on else None
    if expiry is not None and not ref:
        raise ValidationError("exemption_expires_on requires an exemption_ref")
    fields: dict[str, object] = {"jurisdiction_id": jurisdiction_id, "rate_kind": kind}
    fields.update(exemption_ref=ref, updated_by=actor, note=validation.optional_text("note", note))
    fields["exemption_expires_on"] = expiry.isoformat() if expiry else None
    with store.mutation(actor) as actor:
        customer, jur = get_customer(store, customer_id), get_jurisdiction(store, jurisdiction_id)
        if not jur.active:
            raise BlockedError(f"tax jurisdiction {jur.code} is inactive")
        existing = customer_tax_profile(store, customer_id)
        if existing is None:
            fields["customer_id"] = customer_id
            records.insert_fields(store, "customer_tax_profiles", fields)
        else:
            records.update_fields(store, "customer_tax_profiles", existing.id, fields)
        detail = f"{customer.code} -> {jur.code} {kind}" + (f" cert {ref}" if ref else "")
        audit = (store, actor, "customer_tax_profile.set", "customer", customer_id, detail)
        records.audit_change(*audit)
    profile = customer_tax_profile(store, customer_id)
    if profile is None:  # pragma: no cover - just written in this transaction
        raise BlockedError(f"tax profile for customer {customer_id} vanished")
    return profile


def customer_tax_profile(store: Store, customer_id: int) -> CustomerTaxProfile | None:
    row = store.query_one(
        f"SELECT {_PROFILE} FROM customer_tax_profiles WHERE customer_id = ?", (customer_id,)
    )
    return records.from_row(CustomerTaxProfile, row) if row is not None else None


class TaxDetermination(NamedTuple):
    customer_id: int
    on: _date
    jurisdiction_code: str
    kind: str
    source: str
    rate_pct: Decimal
    exemption_expired: bool
    reason: str
    subtotal_cents: int = 0
    tax_cents: int = 0


def resolve_tax(
    store: Store, customer_id: int, *, on: _date, subtotal_cents: int = 0
) -> TaxDetermination:
    """Determine the rate for a customer on a date; see module precedence."""
    if subtotal_cents < 0:
        raise ValidationError("subtotal_cents must not be negative")
    customer = get_customer(store, customer_id)
    profile = customer_tax_profile(store, customer_id)
    if profile is None:
        rate = tax_rate(store)
        head = (customer_id, on, "", "standard", "lab_default", rate, False)
        reason = f"no tax profile for {customer.code}; lab default rate applies"
        return TaxDetermination(
            *head, reason, subtotal_cents, compute_tax_cents(subtotal_cents, rate)
        )
    jur = get_jurisdiction(store, profile.jurisdiction_id)
    expired = bool(
        profile.exemption_ref
        and profile.exemption_expires_on is not None
        and profile.exemption_expires_on < on
    )
    if profile.exemption_ref and not expired:
        head = (customer_id, on, jur.code, "exempt", "exemption", Decimal(0), False)
        reason = f"exemption certificate {profile.exemption_ref} valid on {on}"
        return TaxDetermination(*head, reason, subtotal_cents, 0)
    kind = "standard" if expired else profile.rate_kind
    row = store.query_one(
        "SELECT rate_pct FROM tax_rate_periods WHERE jurisdiction_id = ? AND kind = ?"
        " AND effective_from <= ? AND COALESCE(effective_to, '9999-12-31') >= ?",
        (jur.id, kind, on.isoformat(), on.isoformat()),
    )
    if row is None:
        raise BlockedError(f"no {kind} tax rate for {jur.code} covering {on}")
    rate = Decimal(str(row["rate_pct"]))
    reason = (
        f"exemption certificate {profile.exemption_ref} expired"
        f" {profile.exemption_expires_on}; standard {jur.code} rate applies"
        if expired
        else f"{jur.code} {kind} rate period covering {on}"
    )
    head = (customer_id, on, jur.code, kind, "jurisdiction", rate, expired)
    return TaxDetermination(*head, reason, subtotal_cents, compute_tax_cents(subtotal_cents, rate))


def set_jurisdiction_active(
    store: Store, *, actor: str, jurisdiction_id: int, active: bool
) -> TaxJurisdiction:
    """Retire or revive a jurisdiction; existing profiles keep resolving."""
    with store.mutation(actor) as actor:
        jur = get_jurisdiction(store, jurisdiction_id)
        verb = "activate" if active else "deactivate"
        records.flip_active(
            store,
            actor=actor,
            table="tax_jurisdictions",
            entity_type="tax_jurisdiction",
            entity_id=jurisdiction_id,
            code=jur.code,
            current=jur.active,
            active=active,
            action=f"tax_jurisdiction.{verb}",
        )
    return get_jurisdiction(store, jurisdiction_id)


def record_invoice_determination(
    store: Store, invoice_id: int, customer_id: int, on: _date, subtotal_cents: int
) -> TaxDetermination:
    """Resolve and snapshot the determination inside the issuing transaction.

    The caller (invoice issue) owns the transaction, so a blocked
    determination rolls the whole issue back instead of leaving an
    issued invoice with an unexplained tax figure.
    """
    found = resolve_tax(store, customer_id, on=on, subtotal_cents=subtotal_cents)
    profile = customer_tax_profile(store, customer_id)
    fields: dict[str, object] = {"invoice_id": invoice_id, "customer_id": customer_id}
    fields["jurisdiction_id"] = profile.jurisdiction_id if profile else None
    fields.update(jurisdiction_code=found.jurisdiction_code, kind=found.kind, source=found.source)
    fields["rate_pct"] = validation.decimal_text(found.rate_pct)
    fields.update(subtotal_cents=subtotal_cents, tax_cents=found.tax_cents, reason=found.reason)
    fields["determined_on"] = on.isoformat()
    fields["exemption_expired"] = 1 if found.exemption_expired else 0
    records.insert_fields(store, "invoice_tax_determinations", fields)
    return found


def invoice_determination(store: Store, invoice_id: int) -> TaxDetermination | None:
    row = store.query_one(
        "SELECT customer_id, determined_on, jurisdiction_code, kind, source, rate_pct,"
        " exemption_expired, reason, subtotal_cents, tax_cents"
        " FROM invoice_tax_determinations WHERE invoice_id = ?",
        (invoice_id,),
    )
    if row is None:
        return None
    head = (int(row["customer_id"]), _date.fromisoformat(str(row["determined_on"])))
    middle = (str(row["jurisdiction_code"]), str(row["kind"]), str(row["source"]))
    tail = (Decimal(str(row["rate_pct"])), bool(row["exemption_expired"]), str(row["reason"]))
    amounts = (int(row["subtotal_cents"]), int(row["tax_cents"]))
    return TaxDetermination._make(head + middle + tail + amounts)


class JurisdictionTaxPeriod(NamedTuple):
    jurisdiction_code: str
    period: str
    invoices: int
    subtotal_cents: int
    tax_cents: int
    exempt_invoices: int
    expired_certificates: int


def tax_report_by_jurisdiction(
    store: Store, *, start: str, end: str
) -> list[JurisdictionTaxPeriod]:
    """Issued/paid tax grouped by jurisdiction and issue month.

    Invoices issued before determinations existed group under an
    empty jurisdiction code with their snapshotted tax, so the
    report still reconciles to the lab-wide tax report.
    """
    first, last = parse_date("from", start), parse_date("to", end)
    if last < first:
        raise ValidationError("to must not be before from")
    rows = store.query_all(
        "SELECT COALESCE(d.jurisdiction_code, '') AS code,"
        " substr(i.issued_on, 1, 7) AS period, COUNT(*) AS invoices,"
        " COALESCE(SUM((SELECT SUM(l.amount_cents) FROM invoice_lines l"
        "  WHERE l.invoice_id = i.id)), 0) AS subtotal_cents,"
        " COALESCE(SUM(i.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(CASE WHEN d.source = 'exemption' THEN 1 ELSE 0 END), 0) AS exempt,"
        " COALESCE(SUM(d.exemption_expired), 0) AS expired"
        " FROM invoices i LEFT JOIN invoice_tax_determinations d ON d.invoice_id = i.id"
        " WHERE i.status IN ('issued', 'paid') AND i.issued_on BETWEEN ? AND ?"
        " GROUP BY code, period ORDER BY code, period",
        (first.isoformat(), last.isoformat()),
    )
    return [
        JurisdictionTaxPeriod(
            str(row["code"]),
            str(row["period"]),
            int(row["invoices"]),
            int(row["subtotal_cents"]),
            int(row["tax_cents"]),
            int(row["exempt"]),
            int(row["expired"]),
        )
        for row in rows
    ]
