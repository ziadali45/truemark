"""Payment reminders."""

import pytest

from helpers import ACTOR
from test_credit import draft_invoice
from truemark import dunning
from truemark.billing import transition_invoice
from truemark.errors import BlockedError, ConflictError
from truemark.specs import InvoiceStatus
from truemark.store import Store


def test_reminder_escalation(store: Store) -> None:
    _customer_id, invoice_id = draft_invoice(store, "INV-D1")
    fields = {"actor": ACTOR, "invoice_id": invoice_id, "target": InvoiceStatus.ISSUED}
    transition_invoice(store, on="2026-11-01", **fields)
    assert dunning.due_reminders(store, as_of="2026-11-15") == []
    due = dunning.due_reminders(store, as_of="2026-12-05")
    assert [(row.number, row.next_level, row.days_overdue) for row in due] == [("INV-D1", 1, 4)]
    with pytest.raises(BlockedError):
        dunning.record_reminder(
            store, actor=ACTOR, invoice_id=invoice_id, level=2, sent_on="2026-12-05"
        )
    dunning.record_reminder(
        store, actor=ACTOR, invoice_id=invoice_id, level=1, sent_on="2026-12-05"
    )
    with pytest.raises(ConflictError):
        dunning.record_reminder(
            store, actor=ACTOR, invoice_id=invoice_id, level=1, sent_on="2026-12-06"
        )
    assert dunning.due_reminders(store, as_of="2026-12-10") == []
    due = dunning.due_reminders(store, as_of="2026-12-20")
    assert due[0].next_level == 2
    assert [row.level for row in dunning.list_reminders(store, invoice_id)] == [1]
    assert dunning.level_for_age(0) == 0
    assert dunning.level_for_age(31) == 3
