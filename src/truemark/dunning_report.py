"""Dunning schedule for one invoice and reminder effectiveness."""

from datetime import timedelta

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
