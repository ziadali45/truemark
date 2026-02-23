"""Retention disposition: the due queue and its guarded execution.

The queue names records past their policy cutoff not already
dispositioned, flagging those an active legal hold protects.
Execution re-checks each candidate in its own transaction and
writes a ledger line per record; source rows are never deleted
here, and the unique line bars a second disposition.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.retention import (
    CUSTOMER_COLUMN,
    CUSTOMER_LINK,
    RECORD_TYPES,
    record_query,
    retention_cutoff,
)
from truemark.retention_policy import policy_years
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code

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


class DispositionExecution(NamedTuple):
    id: int
    code: str
    record_type: str
    method: str
    as_of: date
    retention_years: int
    executed_count: int
    held_skipped: int
    executed_by: str
    executed_on: date
    note: str


class DispositionLine(NamedTuple):
    id: int
    execution_id: int
    record_type: str
    record_id: int
    record_date: date


_EXECUTION_COLUMNS = (
    "id, code, record_type, method, as_of, retention_years, executed_count,"
    " held_skipped, executed_by, executed_on, note"
)


def execute_disposition(
    store: Store,
    *,
    actor: str,
    code: str,
    record_type: str,
    method: str,
    as_of: str,
    executed_on: str,
    limit: int = 100,
    note: str = "",
) -> DispositionExecution:
    """Disposition the oldest executable due records of one type.

    Held records are skipped and counted, never touched. Refused
    outright when nothing is executable, so an execution row always
    means records actually left the queue.
    """
    cleaned = require_code("code", code)
    require_choice("method", method, METHODS)
    if not 1 <= limit <= 500:
        raise ValidationError("limit must be between 1 and 500")
    as_of_day = parse_date("as_of", as_of)
    executed_day = parse_date("executed_on", executed_on)
    if executed_day < as_of_day:
        raise ValidationError("executed_on is before as_of")
    years = policy_years(store, record_type)
    cutoff = retention_cutoff(as_of=as_of, retention_years=years)
    with store.mutation(actor) as actor:
        due = _due_rows(store, record_type, cutoff, limit + 500)
        executable = [row for row in due if not row.held][:limit]
        held_skipped = sum(1 for row in due if row.held)
        if not executable:
            raise BlockedError(
                f"no executable {record_type} records due; {held_skipped} held by legal hold"
            )
        execution_id = records.create_coded(
            store,
            actor,
            "disposition_executions",
            "disposition execution",
            "disposition_execution",
            cleaned,
            {
                "record_type": record_type,
                "method": method,
                "as_of": as_of_day.isoformat(),
                "retention_years": years,
                "executed_count": len(executable),
                "held_skipped": held_skipped,
                "executed_by": actor,
                "executed_on": executed_day.isoformat(),
                "note": optional_text("note", note, max_length=1000),
            },
            audit_action="retention.disposition_execute",
        )
        for row in executable:
            records.insert_fields(
                store,
                "disposition_lines",
                {
                    "execution_id": execution_id,
                    "record_type": record_type,
                    "record_id": row.record_id,
                    "record_date": row.record_date.isoformat(),
                },
            )
    return get_execution(store, execution_id)


def get_execution(store: Store, execution_id: int) -> DispositionExecution:
    args = (store, DispositionExecution, "disposition_executions", _EXECUTION_COLUMNS)
    return records.get_record(*args, execution_id, "disposition execution")


def list_executions(
    store: Store, *, record_type: str | None = None, limit: int | None = None, offset: int = 0
) -> list[DispositionExecution]:
    if record_type is not None and record_type not in RECORD_TYPES:
        raise ValidationError(f"unknown record type: {record_type}")
    args = (store, DispositionExecution, "disposition_executions", _EXECUTION_COLUMNS)
    filters = [("record_type", record_type)]
    return records.list_filtered(*args, filters, "executed_on, code", (limit, offset))


def execution_lines(store: Store, execution_id: int) -> list[DispositionLine]:
    get_execution(store, execution_id)
    return records.list_records(
        store,
        DispositionLine,
        "SELECT id, execution_id, record_type, record_id, record_date"
        " FROM disposition_lines WHERE execution_id = ? ORDER BY record_date, id",
        (execution_id,),
    )


class ExecutionSummary(NamedTuple):
    record_type: str
    method: str
    executions: int
    records_dispositioned: int
    held_skipped: int
    last_executed_on: date | None


def execution_summary(store: Store) -> list[ExecutionSummary]:
    """What has actually left, by record type and method.

    Held-skipped accumulates across executions, so a type whose
    queue keeps hitting the same legal hold is visible as a
    growing skip count rather than a silent stall.
    """
    rows = store.query_all(
        "SELECT record_type, method, COUNT(*) AS executions,"
        " COALESCE(SUM(executed_count), 0) AS dispositioned,"
        " COALESCE(SUM(held_skipped), 0) AS skipped,"
        " MAX(executed_on) AS last_on"
        " FROM disposition_executions GROUP BY record_type, method",
        (),
    )
    by_pair = {(str(row["record_type"]), str(row["method"])): row for row in rows}
    summary: list[ExecutionSummary] = []
    for record_type in RECORD_TYPES:
        for method in METHODS:
            row = by_pair.get((record_type, method))
            if row is None:
                continue
            summary.append(
                ExecutionSummary(
                    record_type,
                    method,
                    int(row["executions"]),
                    int(row["dispositioned"]),
                    int(row["skipped"]),
                    date.fromisoformat(str(row["last_on"])) if row["last_on"] else None,
                )
            )
    return summary
