"""Payment reminders (dunning) for overdue invoices.

Levels escalate with age past the due date: level 1 from day 1,
level 2 from day 15, level 3 from day 31. Each level is recorded
once per invoice, in order, so the reminder history is an audit
trail of collection effort. An invoice with no due date (issued
before terms existed) falls back to issued_on + 30 days.
"""

from datetime import date
from typing import NamedTuple

from truemark.billing import get_invoice
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.records import audit_change, from_row, insert_fields
from truemark.reports_common import invoice_balance_sql
from truemark.specs import InvoiceStatus
from truemark.store import Store
from truemark.validation import require_text

CHANNELS = ("email", "phone", "letter", "other")
LEVEL_START_DAYS = {1: 1, 2: 15, 3: 31}


class Reminder(NamedTuple):
    id: int
    invoice_id: int
    level: int
    sent_on: date
    sent_by: str
    channel: str
    note: str


def level_for_age(days_overdue: int) -> int:
    """Highest reminder level earned at this age (0 = not overdue)."""
    level = 0
    for candidate, start in sorted(LEVEL_START_DAYS.items()):
        if days_overdue >= start:
            level = candidate
    return level


def list_reminders(store: Store, invoice_id: int) -> list[Reminder]:
    get_invoice(store, invoice_id)
    rows = store.query_all(
        "SELECT id, invoice_id, level, sent_on, sent_by, channel, note"
        " FROM invoice_reminders WHERE invoice_id = ? ORDER BY level",
        (invoice_id,),
    )
    return [from_row(Reminder, row) for row in rows]


def record_reminder(
    store: Store,
    *,
    actor: str,
    invoice_id: int,
    level: int,
    sent_on: str,
    channel: str = "email",
    note: str = "",
) -> Reminder:
    if level not in LEVEL_START_DAYS:
        raise ValidationError("reminder level must be 1, 2 or 3")
    if channel not in CHANNELS:
        raise ValidationError(f"channel must be one of {', '.join(CHANNELS)}")
    when = parse_date("sent_on", sent_on)
    note = require_text("note", note, max_length=500) if note.strip() else ""
    with store.mutation(actor) as actor:
        invoice = get_invoice(store, invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise BlockedError(f"invoice {invoice.number} is not open for reminders")
        existing = {entry.level for entry in list_reminders(store, invoice_id)}
        if level in existing:
            raise ConflictError(f"level {level} reminder already sent for {invoice.number}")
        if level > 1 and level - 1 not in existing:
            raise BlockedError(f"send level {level - 1} before level {level}")
        reminder_id = insert_fields(
            store,
            "invoice_reminders",
            {
                "invoice_id": invoice_id,
                "level": level,
                "sent_on": when.isoformat(),
                "sent_by": actor,
                "channel": channel,
                "note": note,
            },
        )
        audit_change(
            store,
            actor,
            "invoice.reminder",
            "invoice",
            invoice_id,
            f"{invoice.number} level {level} via {channel}",
        )
    return Reminder(
        id=reminder_id,
        invoice_id=invoice_id,
        level=level,
        sent_on=when,
        sent_by=actor,
        channel=channel,
        note=note,
    )


class DueReminder(NamedTuple):
    invoice_id: int
    number: str
    customer_code: str
    due_on: date
    days_overdue: int
    balance_cents: int
    next_level: int
    last_level_sent: int


def due_reminders(store: Store, *, as_of: str) -> list[DueReminder]:
    """Open overdue invoices whose next reminder level is now due."""
    when = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT i.id AS invoice_id, i.number, c.code AS customer_code,"
        " COALESCE(i.due_on, date(i.issued_on, '+30 days')) AS due_on,"
        f" {invoice_balance_sql('i')} AS balance_cents,"
        " COALESCE((SELECT MAX(r.level) FROM invoice_reminders r"
        "  WHERE r.invoice_id = i.id), 0) AS last_level"
        " FROM invoices i JOIN customers c ON c.id = i.customer_id"
        " WHERE i.status = 'issued' ORDER BY due_on, i.number",
    )
    due = []
    for row in rows:
        due_on = date.fromisoformat(str(row["due_on"]))
        days = (when - due_on).days
        earned = level_for_age(days)
        last = int(row["last_level"])
        balance = int(row["balance_cents"])
        if balance > 0 and earned > last:
            due.append(
                DueReminder(
                    invoice_id=int(row["invoice_id"]),
                    number=str(row["number"]),
                    customer_code=str(row["customer_code"]),
                    due_on=due_on,
                    days_overdue=days,
                    balance_cents=balance,
                    next_level=last + 1,
                    last_level_sent=last,
                )
            )
    return sorted(due, key=lambda entry: (-entry.days_overdue, entry.number))
