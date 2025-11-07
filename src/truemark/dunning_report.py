"""Dunning schedule for one invoice and reminder effectiveness."""

from datetime import timedelta
from typing import NamedTuple

from truemark.billing import get_invoice
from truemark.dunning import list_reminders
from truemark.dunning_policy import ScheduledReminder, reminder_schedule
from truemark.errors import ValidationError
from truemark.store import Store


def invoice_schedule(store: Store, invoice_id: int) -> list[ScheduledReminder]:
    """Policy calendar for an invoice, marking levels already sent."""
    invoice = get_invoice(store, invoice_id)
    if invoice.due_on is not None:
        due_on = invoice.due_on
    elif invoice.issued_on is not None:
        due_on = invoice.issued_on + timedelta(days=30)
    else:
        raise ValidationError(f"invoice {invoice.number} has no due or issue date")
    sent = frozenset(entry.level for entry in list_reminders(store, invoice_id))
    return reminder_schedule(due_on, sent_levels=sent)


class LevelEffectiveness(NamedTuple):
    level: int
    reminders: int
    invoices: int
    responded: int
    response_percent: float
    collected_cents: int


def effectiveness(store: Store, *, window_days: int = 14) -> list[LevelEffectiveness]:
    """Payments landing within ``window_days`` after each reminder."""
    if window_days < 0:
        raise ValidationError("window_days must not be negative")
    rows = store.query_all(
        "SELECT r.level AS level, COUNT(*) AS reminders,"
        " COUNT(DISTINCT r.invoice_id) AS invoices,"
        " SUM(CASE WHEN EXISTS (SELECT 1 FROM payments p"
        "   WHERE p.invoice_id = r.invoice_id"
        "   AND julianday(p.received_on) - julianday(r.sent_on)"
        "       BETWEEN 0 AND ?) THEN 1 ELSE 0 END) AS responded,"
        " COALESCE((SELECT SUM(p.amount_cents) FROM payments p"
        "   JOIN invoice_reminders r2 ON r2.invoice_id = p.invoice_id"
        "   WHERE r2.level = r.level"
        "   AND julianday(p.received_on) - julianday(r2.sent_on)"
        "       BETWEEN 0 AND ?), 0) AS collected"
        " FROM invoice_reminders r GROUP BY r.level ORDER BY r.level",
        (window_days, window_days),
    )
    return [
        LevelEffectiveness(
            level=int(row["level"]),
            reminders=int(row["reminders"]),
            invoices=int(row["invoices"]),
            responded=int(row["responded"] or 0),
            response_percent=round(100.0 * int(row["responded"] or 0) / int(row["reminders"]), 1),
            collected_cents=int(row["collected"] or 0),
        )
        for row in rows
    ]
