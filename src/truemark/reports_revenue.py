"""Recognised revenue reports: by customer and by calendar month."""

import sqlite3
from datetime import date
from typing import NamedTuple

from truemark.records import row_int as _count
from truemark.records import row_text as _text
from truemark.reports_common import invoice_balance_sql, invoice_collected_sql, validate_range
from truemark.store import Store


class CustomerRevenue(NamedTuple):
    customer_id: int
    customer_code: str
    invoices: int
    revenue_cents: int
    outstanding_cents: int
    paid_cents: int


class PeriodRevenue(NamedTuple):
    period: str
    invoices: int
    revenue_cents: int
    outstanding_cents: int
    paid_cents: int


_REVENUE_AGGREGATES = f"""
               COUNT(*) AS invoices,
               COALESCE(SUM(COALESCE((SELECT SUM(rl.amount_cents)
                                       FROM invoice_lines rl
                                      WHERE rl.invoice_id = i.id), 0)), 0)
                   AS revenue_cents,
               COALESCE(SUM(CASE WHEN i.status = 'issued'
                                 THEN {invoice_balance_sql("i")} ELSE 0 END), 0)
                   AS outstanding_cents,
               COALESCE(SUM({invoice_collected_sql("i")}), 0) AS paid_cents
"""


def _revenue_rows(store: Store, start: date, end: date, *, by_customer: bool) -> list[sqlite3.Row]:
    validate_range(start, end)
    if by_customer:
        select = "c.id AS customer_id, c.code AS customer_code,"
        join = "JOIN customers c ON c.id = i.customer_id"
        group_order = "GROUP BY c.id, c.code ORDER BY revenue_cents DESC, c.code"
    else:
        select = "substr(i.issued_on, 1, 7) AS period,"
        join = ""
        group_order = "GROUP BY period ORDER BY period"
    return list(
        store.query_all(
            f"""
        SELECT {select} {_REVENUE_AGGREGATES}
        FROM invoices i
        {join}
        WHERE i.status IN ('issued', 'paid')
          AND i.issued_on >= ? AND i.issued_on <= ?
        {group_order}
        """,
            (start.isoformat(), end.isoformat()),
        )
    )


def _revenue_amounts(row: sqlite3.Row) -> dict[str, int]:
    return {
        "invoices": _count(row, "invoices"),
        "revenue_cents": _count(row, "revenue_cents"),
        "outstanding_cents": _count(row, "outstanding_cents"),
        "paid_cents": _count(row, "paid_cents"),
    }


def revenue_by_customer(store: Store, *, start: date, end: date) -> list[CustomerRevenue]:
    """Recognised revenue per customer for invoices issued in range.

    Draft and void invoices are not revenue. Outstanding is the
    balance after payments and credit notes; paid is cash collected
    (payments, plus legacy invoices marked paid by hand). Largest
    first.
    """
    rows = _revenue_rows(store, start, end, by_customer=True)
    return [
        CustomerRevenue(
            customer_id=_count(row, "customer_id"),
            customer_code=_text(row, "customer_code"),
            **_revenue_amounts(row),
        )
        for row in rows
    ]


def revenue_by_period(store: Store, *, start: date, end: date) -> list[PeriodRevenue]:
    """Recognised revenue per calendar month (``YYYY-MM``) in range."""
    rows = _revenue_rows(store, start, end, by_customer=False)
    return [PeriodRevenue(period=_text(row, "period"), **_revenue_amounts(row)) for row in rows]
