"""Multi-currency invoicing support.

Invoices carry a currency; exchange rates are recorded with an
effective date and conversions use exact Decimal arithmetic
with banker's rounding to whole cents. A missing rate is an
error, never a silent 1.0.
"""

import re
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import parse_decimal

_CODE = re.compile(r"^[A-Z]{3}$")


class ExchangeRate(NamedTuple):
    id: int
    from_currency: str
    to_currency: str
    rate: str
    effective_on: date
    recorded_by: str


_COLUMNS = "id, from_currency, to_currency, rate, effective_on, recorded_by"


def require_currency(field: str, value: str) -> str:
    cleaned = value.strip().upper()
    if not _CODE.match(cleaned):
        raise ValidationError(f"{field} must be a three-letter currency code")
    return cleaned


def set_rate(
    store: Store,
    *,
    actor: str,
    from_currency: str,
    to_currency: str,
    rate: str,
    effective_on: str,
) -> ExchangeRate:
    source = require_currency("from_currency", from_currency)
    target = require_currency("to_currency", to_currency)
    if source == target:
        raise ValidationError("from_currency and to_currency must differ")
    parsed = parse_decimal("rate", rate)
    if parsed <= 0:
        raise ValidationError("rate must be positive")
    day = parse_date("effective_on", effective_on)
    with store.mutation(actor) as actor:
        existing = store.query_one(
            "SELECT id FROM exchange_rates WHERE from_currency = ?"
            " AND to_currency = ? AND effective_on = ?",
            (source, target, day.isoformat()),
        )
        if existing is not None:
            raise BlockedError(f"rate {source}->{target} already recorded for {day}")
        rate_id = records.insert_fields(
            store,
            "exchange_rates",
            {
                "from_currency": source,
                "to_currency": target,
                "rate": format(parsed.normalize(), "f"),
                "effective_on": day.isoformat(),
                "recorded_by": actor,
            },
        )
        records.audit_change(
            store, actor, "currency.rate", "exchange_rate", rate_id, f"{source}->{target} {parsed}"
        )
    return records.get_record(
        store, ExchangeRate, "exchange_rates", _COLUMNS, rate_id, "exchange rate"
    )


def rate_on(store: Store, *, from_currency: str, to_currency: str, on: str) -> Decimal:
    """Latest rate effective on or before the date; inverse fallback."""
    source = require_currency("from_currency", from_currency)
    target = require_currency("to_currency", to_currency)
    if source == target:
        return Decimal(1)
    day = parse_date("on", on)
    row = store.query_one(
        "SELECT rate FROM exchange_rates WHERE from_currency = ?"
        " AND to_currency = ? AND effective_on <= ?"
        " ORDER BY effective_on DESC LIMIT 1",
        (source, target, day.isoformat()),
    )
    if row is not None:
        return Decimal(str(row["rate"]))
    inverse = store.query_one(
        "SELECT rate FROM exchange_rates WHERE from_currency = ?"
        " AND to_currency = ? AND effective_on <= ?"
        " ORDER BY effective_on DESC LIMIT 1",
        (target, source, day.isoformat()),
    )
    if inverse is not None:
        return Decimal(1) / Decimal(str(inverse["rate"]))
    raise BlockedError(f"no {source}->{target} exchange rate on or before {day}")


def convert_cents(
    store: Store, *, amount_cents: int, from_currency: str, to_currency: str, on: str
) -> int:
    rate = rate_on(store, from_currency=from_currency, to_currency=to_currency, on=on)
    converted = (Decimal(amount_cents) * rate).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
    return int(converted)


def list_rates(store: Store, *, limit: int | None = None, offset: int = 0) -> list[ExchangeRate]:
    return records.list_filtered(
        store,
        ExchangeRate,
        "exchange_rates",
        _COLUMNS,
        [],
        "effective_on DESC, from_currency, to_currency",
        (limit, offset),
    )


def outstanding_by_currency(
    store: Store, *, base_currency: str, as_of: str
) -> list[dict[str, object]]:
    """Issued invoice totals per currency, converted to the base."""
    base = require_currency("base_currency", base_currency)
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT inv.currency AS currency,"
        " COALESCE(SUM(line.amount_cents), 0) AS total_cents,"
        " COUNT(DISTINCT inv.id) AS invoices"
        " FROM invoices inv LEFT JOIN invoice_lines line ON line.invoice_id = inv.id"
        " WHERE inv.status = 'issued' GROUP BY inv.currency ORDER BY inv.currency"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        currency = str(row["currency"])
        total = int(row["total_cents"])
        report.append(
            {
                "currency": currency,
                "invoices": int(row["invoices"]),
                "total_cents": total,
                "base_currency": base,
                "converted_cents": convert_cents(
                    store,
                    amount_cents=total,
                    from_currency=currency,
                    to_currency=base,
                    on=day.isoformat(),
                ),
            }
        )
    return report
