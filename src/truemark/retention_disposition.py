"""Retention disposition: the due queue and its guarded execution.

The queue names records past their policy cutoff not already
dispositioned, flagging those an active legal hold protects.
Execution re-checks each candidate in its own transaction and
writes a ledger line per record; source rows are never deleted
here, and the unique line bars a second disposition.
"""

from datetime import date
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.retention import (
    CUSTOMER_COLUMN,
    CUSTOMER_LINK,
    RECORD_TYPES,
    record_query,
    retention_cutoff,
)
from truemark.retention_policy import policy_years
from truemark.store import Store

METHODS = ("archive", "destroy", "return")


class DueRecord(NamedTuple):
    record_type: str
    record_id: int
    record_date: date
    cutoff_on: date
    days_overdue: int
    held: bool


def _due_rows(store: Store, record_type: str, cutoff: date, limit: int) -> list[DueRecord]:
    """Due records of one type; table and columns are whitelisted constants."""
    date_column, condition = record_query(record_type)
    join = CUSTOMER_LINK.get(record_type)
    customer_clause = ""
    if join is not None:
        customer_clause = (
            " OR (h.customer_id IS NOT NULL AND h.customer_id = "
            + CUSTOMER_COLUMN[record_type]
            + ")"
        )
    sql = (
        "SELECT t.id AS record_id, t." + date_column + " AS record_date,"
        " EXISTS (SELECT 1 FROM legal_holds h"
        " WHERE h.record_type = ? AND h.status = 'active'"
        " AND (h.record_id = t.id"
        " OR (h.record_id IS NULL AND h.customer_id IS NULL)" + customer_clause + ")) AS held"
        " FROM "
        + record_type
        + " t "
        + (join or "")
        + " WHERE "
        + condition.replace("status", "t.status", 1)
        + " AND t."
        + date_column
        + " IS NOT NULL AND t."
        + date_column
        + " < ?"
        " AND NOT EXISTS (SELECT 1 FROM disposition_lines d"
        " WHERE d.record_type = ? AND d.record_id = t.id)"
        " ORDER BY t." + date_column + ", t.id LIMIT ?"
    )
    rows = store.query_all(sql, (record_type, cutoff.isoformat(), record_type, limit))
    due: list[DueRecord] = []
    for row in rows:
        record_date = date.fromisoformat(str(row["record_date"]))
        due.append(
            DueRecord(
                record_type,
                int(row["record_id"]),
                record_date,
                cutoff,
                (cutoff - record_date).days,
                bool(int(row["held"])),
            )
        )
    return due


def disposition_queue(
    store: Store, *, as_of: str, record_type: str | None = None, limit: int = 100
) -> list[DueRecord]:
    """Oldest due records first, held ones flagged rather than hidden."""
    if not 1 <= limit <= 500:
        raise ValidationError("limit must be between 1 and 500")
    parse_date("as_of", as_of)
    types = (record_type,) if record_type is not None else RECORD_TYPES
    queue: list[DueRecord] = []
    for current in types:
        years = policy_years(store, current)
        cutoff = retention_cutoff(as_of=as_of, retention_years=years)
        queue.extend(_due_rows(store, current, cutoff, limit))
    queue.sort(key=lambda entry: (entry.record_date, entry.record_type, entry.record_id))
    return queue[:limit]


class QueueSummary(NamedTuple):
    record_type: str
    due: int
    held: int
    executable: int
    oldest_on: date | None


def queue_summary(store: Store, *, as_of: str) -> list[QueueSummary]:
    """Due, held and executable counts per record type."""
    parse_date("as_of", as_of)
    summary: list[QueueSummary] = []
    for record_type in RECORD_TYPES:
        years = policy_years(store, record_type)
        cutoff = retention_cutoff(as_of=as_of, retention_years=years)
        rows = _due_rows(store, record_type, cutoff, 100000)
        held = sum(1 for row in rows if row.held)
        summary.append(
            QueueSummary(
                record_type,
                len(rows),
                held,
                len(rows) - held,
                rows[0].record_date if rows else None,
            )
        )
    return summary
