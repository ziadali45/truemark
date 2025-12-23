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
from truemark.records import audit_change, from_row, insert_fields, update_fields
from truemark.reports_common import invoice_balance_sql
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


class Level4Invoice(NamedTuple):
    customer_id: int
    customer_code: str
    invoice_id: int
    number: str
    balance_cents: int
    days_overdue: int


def level4_invoices(store: Store, *, as_of: str) -> list[Level4Invoice]:
    """Invoices earning a hold: balance owing, level-4 age and
    reminder recorded, no pending promise still in date."""
    when = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT i.customer_id, c.code AS customer_code, i.id AS invoice_id,"
        " i.number, COALESCE(i.due_on, date(i.issued_on, '+30 days')) AS due_on,"
        " " + invoice_balance_sql("i") + " AS balance_cents"
        " FROM invoices i JOIN customers c ON c.id = i.customer_id"
        " WHERE i.status = 'issued'"
        " AND EXISTS (SELECT 1 FROM invoice_reminders r"
        "  WHERE r.invoice_id = i.id AND r.level = 4)"
        " AND NOT EXISTS (SELECT 1 FROM invoice_promises p"
        "  WHERE p.invoice_id = i.id AND p.status = 'pending'"
        "  AND p.promised_on >= ?)"
        " ORDER BY due_on, i.number",
        (when.isoformat(),),
    )
    found: list[Level4Invoice] = []
    for row in rows:
        due_on = date.fromisoformat(str(row["due_on"]))
        days = (when - due_on).days
        balance = int(row["balance_cents"])
        if balance > 0 and days >= LEVEL4_AFTER_DAYS:
            found.append(
                Level4Invoice(
                    customer_id=int(row["customer_id"]),
                    customer_code=str(row["customer_code"]),
                    invoice_id=int(row["invoice_id"]),
                    number=str(row["number"]),
                    balance_cents=balance,
                    days_overdue=days,
                )
            )
    return found


def _release(store: Store, *, actor: str, hold: CreditHold, reason: str, on: date) -> CreditHold:
    update_fields(
        store,
        "customer_credit_holds",
        hold.id,
        {
            "status": "released",
            "released_by": actor,
            "released_on": on.isoformat(),
            "release_reason": reason,
        },
    )
    audit_change(
        store, actor, "customer.credit_hold_released", "customer", hold.customer_id, reason
    )
    return get_hold(store, hold.id)


def release_hold(
    store: Store,
    *,
    actor: str,
    hold_id: int,
    reason: str,
    released_on: str,
    force: bool = False,
) -> CreditHold:
    """Release an active hold; forcing past level 4 is explicit."""
    released = parse_date("released_on", released_on)
    cleaned = require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        hold = get_hold(store, hold_id)
        if hold.status != "active":
            raise ConflictError(f"credit hold {hold_id} is already released")
        if released < hold.placed_on:
            raise ValidationError("released_on must not precede placed_on")
        still = [
            entry
            for entry in level4_invoices(store, as_of=released_on)
            if entry.customer_id == hold.customer_id
        ]
        if still and not force:
            raise BlockedError(
                f"invoice {still[0].number} still qualifies at level 4; pass force to override"
            )
        done = _release(store, actor=actor, hold=hold, reason=cleaned, on=released)
    return done


class SweepResult(NamedTuple):
    placed: tuple[CreditHold, ...]
    released: tuple[CreditHold, ...]


def sweep_holds(store: Store, *, actor: str, as_of: str) -> SweepResult:
    """Place level-4 holds and auto-release stale level-4 holds.

    Manual holds release only by hand; a second sweep is a no-op.
    """
    when = parse_date("as_of", as_of)
    qualifying = level4_invoices(store, as_of=as_of)
    triggers: dict[int, Level4Invoice] = {}
    for entry in qualifying:
        triggers.setdefault(entry.customer_id, entry)
    placed: list[CreditHold] = []
    released: list[CreditHold] = []
    with store.mutation(actor) as actor:
        for customer_id, entry in sorted(triggers.items()):
            if active_hold(store, customer_id) is None:
                placed.append(
                    _place(
                        store,
                        actor=actor,
                        customer_id=customer_id,
                        invoice_id=entry.invoice_id,
                        source="level4",
                        reason=(
                            f"invoice {entry.number} {entry.days_overdue} days"
                            f" overdue, balance {entry.balance_cents} cents"
                        ),
                        placed_on=when,
                    )
                )
        rows = store.query_all(
            "SELECT " + _COLUMNS + " FROM customer_credit_holds"
            " WHERE status = 'active' AND source = 'level4' ORDER BY id"
        )
        for row in rows:
            hold = from_row(CreditHold, row)
            if hold.customer_id not in triggers and when >= hold.placed_on:
                released.append(
                    _release(
                        store,
                        actor=actor,
                        hold=hold,
                        reason="no invoice still qualifies at level 4",
                        on=when,
                    )
                )
    return SweepResult(placed=tuple(placed), released=tuple(released))
