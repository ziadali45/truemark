"""Receivables: customer statements and overdue-invoice dunning list."""

from datetime import date
from typing import NamedTuple

from truemark.customers import get_customer
from truemark.records import list_records
from truemark.reports_common import invoice_balance_sql, validate_range
from truemark.store import Store


class StatementEntry(NamedTuple):
    entry_on: date
    kind: str
    reference: str
    debit_cents: int
    credit_cents: int
    balance_cents: int


class _Movement(NamedTuple):
    entry_on: date
    kind: str
    reference: str
    debit_cents: int
    credit_cents: int


_MOVEMENTS = """
    SELECT i.issued_on AS entry_on, 'invoice' AS kind, i.number AS reference,
           COALESCE((SELECT SUM(l.amount_cents) FROM invoice_lines l
                     WHERE l.invoice_id = i.id), 0) AS debit_cents,
           0 AS credit_cents
    FROM invoices i
    WHERE i.customer_id = ? AND i.status IN ('issued', 'paid')
      AND i.issued_on IS NOT NULL
    UNION ALL
    SELECT p.received_on, 'payment', i.number, 0, p.amount_cents
    FROM payments p JOIN invoices i ON i.id = p.invoice_id
    WHERE i.customer_id = ?
    UNION ALL
    SELECT cn.issued_on, 'credit_note', cn.code, 0, cn.amount_cents
    FROM credit_notes cn JOIN invoices i ON i.id = cn.invoice_id
    WHERE i.customer_id = ?
"""


def customer_statement(
    store: Store, *, customer_id: int, start: date, end: date
) -> list[StatementEntry]:
    """Chronological account movements with a running balance.

    The opening balance carries every movement before ``start``, so
    the closing line is what the customer actually owes at ``end``.
    """
    get_customer(store, customer_id)
    validate_range(start, end)
    movements = list_records(
        store,
        _Movement,
        f"SELECT * FROM ({_MOVEMENTS}) ORDER BY entry_on, kind, reference",
        (customer_id, customer_id, customer_id),
    )
    balance = sum(
        movement.debit_cents - movement.credit_cents
        for movement in movements
        if movement.entry_on < start
    )
    entries: list[StatementEntry] = []
    for movement in movements:
        if not start <= movement.entry_on <= end:
            continue
        balance += movement.debit_cents - movement.credit_cents
        entries.append(
            StatementEntry(
                entry_on=movement.entry_on,
                kind=movement.kind,
                reference=movement.reference,
                debit_cents=movement.debit_cents,
                credit_cents=movement.credit_cents,
                balance_cents=balance,
            )
        )
    return entries


class OverdueInvoice(NamedTuple):
    number: str
    customer_code: str
    issued_on: date
    age_days: int
    balance_cents: int
    level: str


def overdue_invoices(store: Store, *, as_of: date, min_age_days: int = 31) -> list[OverdueInvoice]:
    """Issued invoices with a balance older than the threshold.

    Levels escalate with age: ``reminder`` to 60 days, ``urgent`` to
    90, ``final`` beyond — the dunning sequence a receivables review
    works through, largest balance first within each level.
    """
    return list_records(
        store,
        OverdueInvoice,
        f"""
        SELECT i.number, c.code AS customer_code, i.issued_on,
               CAST(julianday(?) - julianday(i.issued_on) AS INTEGER) AS age_days,
               {invoice_balance_sql("i")} AS balance_cents,
               CASE
                   WHEN julianday(?) - julianday(i.issued_on) > 90 THEN 'final'
                   WHEN julianday(?) - julianday(i.issued_on) > 60 THEN 'urgent'
                   ELSE 'reminder'
               END AS level
        FROM invoices i
        JOIN customers c ON c.id = i.customer_id
        WHERE i.status = 'issued' AND i.issued_on IS NOT NULL
          AND julianday(?) - julianday(i.issued_on) >= ?
          AND {invoice_balance_sql("i")} > 0
        ORDER BY age_days DESC, balance_cents DESC, i.number
        """,
        (
            as_of.isoformat(),
            as_of.isoformat(),
            as_of.isoformat(),
            as_of.isoformat(),
            min_age_days,
        ),
    )
