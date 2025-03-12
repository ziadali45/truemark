"""Procedure revision control.

A procedure's method changes over time; each revision is
drafted, then approved effective from a date, superseding the
previous effective revision in the same transaction. Jobs can
therefore be traced to the revision in force when they ran.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError
from truemark.procedures import get_procedure
from truemark.store import Store
from truemark.validation import require_text


class ProcedureRevision(NamedTuple):
    id: int
    procedure_id: int
    revision_no: int
    summary: str
    effective_on: date | None
    approved_by: str
    status: str


_COLUMNS = "id, procedure_id, revision_no, summary, effective_on, approved_by, status"


def draft_revision(
    store: Store, *, actor: str, procedure_id: int, summary: str
) -> ProcedureRevision:
    cleaned = require_text("summary", summary, max_length=1000)
    with store.mutation(actor) as actor:
        procedure = get_procedure(store, procedure_id)
        row = store.query_one(
            "SELECT COALESCE(MAX(revision_no), 0) AS latest"
            " FROM procedure_revisions WHERE procedure_id = ?",
            (procedure_id,),
        )
        next_no = int(row["latest"]) + 1 if row is not None else 1
        revision_id = records.insert_fields(
            store,
            "procedure_revisions",
            {"procedure_id": procedure_id, "revision_no": next_no, "summary": cleaned},
        )
        records.audit_change(
            store,
            actor,
            "procedure.revision.draft",
            "procedure",
            procedure_id,
            f"{procedure.code} rev {next_no}",
        )
    return get_revision(store, revision_id)


def get_revision(store: Store, revision_id: int) -> ProcedureRevision:
    return records.get_record(
        store, ProcedureRevision, "procedure_revisions", _COLUMNS, revision_id, "procedure revision"
    )


def list_revisions(store: Store, procedure_id: int) -> list[ProcedureRevision]:
    get_procedure(store, procedure_id)
    return records.list_filtered(
        store,
        ProcedureRevision,
        "procedure_revisions",
        _COLUMNS,
        [("procedure_id", procedure_id)],
        "revision_no",
    )


def approve_revision(
    store: Store, *, actor: str, revision_id: int, effective_on: str
) -> ProcedureRevision:
    day = parse_date("effective_on", effective_on)
    with store.mutation(actor) as actor:
        revision = get_revision(store, revision_id)
        records.require_status(
            "procedure revision", f"rev {revision.revision_no}", revision.status, "draft"
        )
        current = current_revision(store, revision.procedure_id)
        if current is not None and current.effective_on is not None:
            if day <= current.effective_on:
                raise BlockedError(
                    f"effective_on {day} must be after current revision"
                    f" effective {current.effective_on}"
                )
            records.update_fields(
                store, "procedure_revisions", current.id, {"status": "superseded"}
            )
        records.update_fields(
            store,
            "procedure_revisions",
            revision_id,
            {"status": "effective", "effective_on": day.isoformat(), "approved_by": actor},
        )
        records.audit_change(
            store,
            actor,
            "procedure.revision.approve",
            "procedure",
            revision.procedure_id,
            f"rev {revision.revision_no}",
        )
    return get_revision(store, revision_id)


def current_revision(store: Store, procedure_id: int) -> ProcedureRevision | None:
    rows = records.list_filtered(
        store,
        ProcedureRevision,
        "procedure_revisions",
        _COLUMNS,
        [("procedure_id", procedure_id), ("status", "effective")],
        "revision_no DESC",
    )
    return rows[0] if rows else None


def revision_in_force(store: Store, procedure_id: int, *, on: str) -> ProcedureRevision | None:
    """The revision effective on a given date, if any."""
    day = parse_date("on", on)
    rows = records.list_records(
        store,
        ProcedureRevision,
        f"SELECT {_COLUMNS} FROM procedure_revisions"
        " WHERE procedure_id = ? AND effective_on IS NOT NULL AND effective_on <= ?"
        " ORDER BY effective_on DESC, revision_no DESC",
        (procedure_id, day.isoformat()),
    )
    return rows[0] if rows else None
