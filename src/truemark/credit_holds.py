"""Customer credit holds: new work stops until the hold releases.

A hold is placed manually or automatically when dunning reaches
level 4 (see :mod:`truemark.dunning_policy`, whose final step
holds new work). One hold may be active per customer. While a
hold is active, creating a calibration job for the customer's
instruments is refused. A level-4 hold releases automatically
once no issued invoice still qualifies; a manual release while
the level-4 condition persists needs an explicit force, so the
override is a decision on record rather than a quiet click.
"""

from datetime import date
from typing import NamedTuple

from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.dunning_policy import DEFAULT_POLICY
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.records import audit_change, from_row, insert_fields
from truemark.store import Store
from truemark.validation import require_text

HOLD_SOURCES = ("manual", "level4")
LEVEL4_AFTER_DAYS = DEFAULT_POLICY[-1].after_days
_COLUMNS = (
    "id, customer_id, invoice_id, source, status, reason,"
    " placed_by, placed_on, released_by, released_on, release_reason"
)


class CreditHold(NamedTuple):
    id: int
    customer_id: int
    invoice_id: int | None
    source: str
    status: str
    reason: str
    placed_by: str
    placed_on: date
    released_by: str
    released_on: date | None
    release_reason: str


def get_hold(store: Store, hold_id: int) -> CreditHold:
    row = store.query_one(
        "SELECT " + _COLUMNS + " FROM customer_credit_holds WHERE id = ?", (hold_id,)
    )
    if row is None:
        raise ValidationError(f"credit hold {hold_id} does not exist")
    return from_row(CreditHold, row)


def active_hold(store: Store, customer_id: int) -> CreditHold | None:
    row = store.query_one(
        "SELECT " + _COLUMNS + " FROM customer_credit_holds"
        " WHERE customer_id = ? AND status = 'active'",
        (customer_id,),
    )
    return from_row(CreditHold, row) if row is not None else None


def list_holds(store: Store, customer_id: int) -> list[CreditHold]:
    get_customer(store, customer_id)
    rows = store.query_all(
        "SELECT " + _COLUMNS + " FROM customer_credit_holds"
        " WHERE customer_id = ? ORDER BY placed_on, id",
        (customer_id,),
    )
    return [from_row(CreditHold, row) for row in rows]


def require_no_credit_hold(store: Store, customer_id: int) -> None:
    """Refuse new work while the customer is on credit hold."""
    hold = active_hold(store, customer_id)
    if hold is not None:
        customer = get_customer(store, customer_id)
        raise BlockedError(
            f"customer {customer.code} is on credit hold since"
            f" {hold.placed_on.isoformat()} ({hold.source}: {hold.reason})"
        )


def _place(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    invoice_id: int | None,
    source: str,
    reason: str,
    placed_on: date,
) -> CreditHold:
    hold_id = insert_fields(
        store,
        "customer_credit_holds",
        {
            "customer_id": customer_id,
            "invoice_id": invoice_id,
            "source": source,
            "reason": reason,
            "placed_by": actor,
            "placed_on": placed_on.isoformat(),
        },
    )
    audit_change(
        store, actor, "customer.credit_hold", "customer", customer_id, f"{source}: {reason}"
    )
    return get_hold(store, hold_id)


def place_hold(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    reason: str,
    placed_on: str,
    invoice_id: int | None = None,
) -> CreditHold:
    """Place a manual hold; refused while another hold is active."""
    placed = parse_date("placed_on", placed_on)
    cleaned = require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        customer = get_customer(store, customer_id)
        if invoice_id is not None:
            row = store.query_one("SELECT customer_id FROM invoices WHERE id = ?", (invoice_id,))
            if row is None or int(row["customer_id"]) != customer_id:
                raise ValidationError(f"invoice {invoice_id} is not {customer.code}'s")
        if active_hold(store, customer_id) is not None:
            raise ConflictError(f"customer {customer.code} already has an active credit hold")
        hold = _place(
            store,
            actor=actor,
            customer_id=customer_id,
            invoice_id=invoice_id,
            source="manual",
            reason=cleaned,
            placed_on=placed,
        )
    return hold
