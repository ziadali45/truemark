"""Customer credit limits and payment terms.

A customer may carry a credit limit (None means no limit) and
payment terms in days. Issuing an invoice stamps its due date from
the terms and is refused when the customer's outstanding balance
plus the new invoice would exceed the limit. Exposure is the sum of
issued-invoice balances after payments and credit notes.
"""

from typing import NamedTuple

from truemark.customers import get_customer
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.records import audit_change
from truemark.reports_common import invoice_balance_sql
from truemark.specs import Customer
from truemark.store import Store


def set_credit_terms(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    credit_limit_cents: int | None,
    payment_terms_days: int,
) -> Customer:
    customer = get_customer(store, customer_id)
    if credit_limit_cents is not None and credit_limit_cents < 0:
        raise ValidationError("credit limit must not be negative")
    if not 0 <= payment_terms_days <= 365:
        raise ValidationError("payment terms must be between 0 and 365 days")
    if (
        customer.credit_limit_cents == credit_limit_cents
        and customer.payment_terms_days == payment_terms_days
    ):
        raise ConflictError(f"credit terms for {customer.code} are unchanged")
    with store.mutation(actor) as actor:
        store.execute(
            "UPDATE customers SET credit_limit_cents = ?, payment_terms_days = ? WHERE id = ?",
            (credit_limit_cents, payment_terms_days, customer_id),
        )
        detail = f"limit={credit_limit_cents} terms={payment_terms_days}d"
        audit_change(store, actor, "customer.credit_terms", "customer", customer_id, detail)
    return get_customer(store, customer_id)


def customer_exposure_cents(store: Store, customer_id: int) -> int:
    """Outstanding balance across the customer's issued invoices."""
    get_customer(store, customer_id)
    row = store.query_one(
        f"SELECT COALESCE(SUM({invoice_balance_sql('i')}), 0) AS exposure"
        " FROM invoices i WHERE i.customer_id = ? AND i.status = 'issued'",
        (customer_id,),
    )
    return int(row["exposure"]) if row is not None else 0


def check_credit(store: Store, customer_id: int, additional_cents: int) -> None:
    """Refuse when exposure plus a new invoice exceeds the limit."""
    customer = get_customer(store, customer_id)
    if customer.credit_limit_cents is None:
        return
    exposure = customer_exposure_cents(store, customer_id)
    if exposure + additional_cents > customer.credit_limit_cents:
        raise BlockedError(
            f"customer {customer.code} credit limit {customer.credit_limit_cents} cents"
            f" would be exceeded: exposure {exposure} + invoice {additional_cents}"
        )


class CreditExposure(NamedTuple):
    customer_code: str
    credit_limit_cents: int | None
    exposure_cents: int
    headroom_cents: int | None
    payment_terms_days: int
    utilisation_pct: float | None


def credit_exposure_report(store: Store) -> list[CreditExposure]:
    """Every customer with a limit or exposure, tightest headroom first."""
    rows = store.query_all(
        "SELECT c.code, c.credit_limit_cents, c.payment_terms_days,"
        f" COALESCE(SUM(CASE WHEN i.status = 'issued' THEN {invoice_balance_sql('i')}"
        " ELSE 0 END), 0) AS exposure"
        " FROM customers c LEFT JOIN invoices i ON i.customer_id = c.id"
        " GROUP BY c.id"
        " HAVING c.credit_limit_cents IS NOT NULL OR exposure > 0"
    )
    report: list[CreditExposure] = []
    for row in rows:
        limit = row["credit_limit_cents"]
        exposure = int(row["exposure"])
        report.append(
            CreditExposure(
                customer_code=str(row["code"]),
                credit_limit_cents=int(limit) if limit is not None else None,
                exposure_cents=exposure,
                headroom_cents=(int(limit) - exposure) if limit is not None else None,
                payment_terms_days=int(row["payment_terms_days"]),
                utilisation_pct=(
                    round(100.0 * exposure / int(limit), 1)
                    if limit is not None and int(limit) > 0
                    else None
                ),
            )
        )
    return sorted(
        report,
        key=lambda entry: (
            entry.headroom_cents is None,
            entry.headroom_cents if entry.headroom_cents is not None else 0,
        ),
    )
