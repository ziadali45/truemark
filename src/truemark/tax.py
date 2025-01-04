"""Sales tax rate setting, computation and reporting.

The lab-wide rate is a percentage stored as exact Decimal text in
lab_settings. Issuing an invoice snapshots the current rate and the
computed tax (half-up to whole cents) onto the invoice, so later
rate changes never rewrite issued invoices. The default rate is
zero: no tax unless configured.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.records import audit_change
from truemark.store import Store
from truemark.validation import decimal_text, parse_decimal

_SETTING_KEY = "tax_rate_pct"


def tax_rate(store: Store) -> Decimal:
    row = store.query_one("SELECT value FROM lab_settings WHERE key = ?", (_SETTING_KEY,))
    if row is None:
        return Decimal(0)
    return Decimal(str(row["value"]))


def set_tax_rate(store: Store, *, actor: str, rate_pct: str) -> Decimal:
    rate = parse_decimal("tax_rate_pct", rate_pct)
    if rate < 0 or rate > 100:
        raise ValidationError("tax rate must be between 0 and 100 percent")
    with store.mutation(actor) as actor:
        store.execute(
            "INSERT INTO lab_settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_SETTING_KEY, decimal_text(rate)),
        )
        audit_change(store, actor, "settings.tax_rate", "settings", 0, f"{rate}%")
    return rate


def compute_tax_cents(subtotal_cents: int, rate_pct: Decimal) -> int:
    """Tax on a subtotal, rounded half-up to whole cents."""
    tax = (Decimal(subtotal_cents) * rate_pct / Decimal(100)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(tax)


class TaxPeriod(NamedTuple):
    period: str
    invoices: int
    subtotal_cents: int
    tax_cents: int
    total_cents: int


def tax_report(store: Store, *, start: str, end: str) -> list[TaxPeriod]:
    """Issued/paid invoice tax grouped by issue month."""
    first = parse_date("from", start)
    last = parse_date("to", end)
    if last < first:
        raise ValidationError("to must not be before from")
    rows = store.query_all(
        "SELECT substr(i.issued_on, 1, 7) AS period, COUNT(*) AS invoices,"
        " COALESCE(SUM((SELECT SUM(l.amount_cents) FROM invoice_lines l"
        "  WHERE l.invoice_id = i.id)), 0) AS subtotal_cents,"
        " COALESCE(SUM(i.tax_cents), 0) AS tax_cents"
        " FROM invoices i"
        " WHERE i.status IN ('issued', 'paid') AND i.issued_on BETWEEN ? AND ?"
        " GROUP BY period ORDER BY period",
        (first.isoformat(), last.isoformat()),
    )
    return [
        TaxPeriod(
            period=str(row["period"]),
            invoices=int(row["invoices"]),
            subtotal_cents=int(row["subtotal_cents"]),
            tax_cents=int(row["tax_cents"]),
            total_cents=int(row["subtotal_cents"]) + int(row["tax_cents"]),
        )
        for row in rows
    ]
