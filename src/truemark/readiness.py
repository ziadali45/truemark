"""Accreditation audit readiness checklists.

An assessment visit is lost in the weeks before it, not on the
day: the scope entry nobody re-read, the authorization that
expired quietly, the traceability certificate filed under the
wrong standard. A readiness checklist turns that scramble into
owned work. Opening one for a named accrediting body and audit
date seeds the standard evidence items — scope currency, CMC
support, personnel authorizations, equipment calibration
status, traceability chain, records retention, internal audit
and management review — each with a category and a required
flag, so the laboratory argues about evidence, not about what
belongs on the list.

Required items are the ones an assessor will ask for first;
they cannot be waived, only completed with named evidence.
Optional items may be waived with a reason, because a small
laboratory legitimately runs some of them on a different
cycle, and the waiver itself is the record an assessor reads.
Closing a checklist as ready is refused while any required
item is pending: a readiness claim the evidence does not
support is exactly the finding the checklist exists to
prevent. Cancelling keeps every item and its evidence, since
a postponed visit still leaves the preparation on record.
"""

from datetime import date
from typing import NamedTuple

from truemark import records, validation
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store

_COLUMNS = "id, code, accrediting_body, owner, status, opened_on, audit_on, opened_by, closed_on, note"
_ITEM_COLUMNS = (
    "id, readiness_id, item_key, category, title, required, status,"
    " evidence, checked_by, checked_on"
)

# (item_key, category, title, required) seeded on every opening.
CHECKLIST = (
    ("scope-current", "scope", "Accreditation scope entries re-read and current", True),
    ("cmc-evidence", "scope", "CMC claims supported by current budgets", True),
    ("personnel-authorizations", "personnel", "Operator authorizations in date", True),
    ("equipment-calibrated", "equipment", "Reference equipment inside calibration", True),
    ("traceability-chain", "traceability", "Traceability chain certificates filed", True),
    ("internal-audit-done", "quality", "Internal audit completed this cycle", True),
    ("records-retention", "records", "Records retention schedule reviewed", False),
    ("management-review", "quality", "Management review minutes available", False),
)


class Readiness(NamedTuple):
    id: int
    code: str
    accrediting_body: str
    owner: str
    status: str
    opened_on: date
    audit_on: date
    opened_by: str
    closed_on: date | None
    note: str


class ReadinessItem(NamedTuple):
    id: int
    readiness_id: int
    item_key: str
    category: str
    title: str
    required: bool
    status: str
    evidence: str
    checked_by: str
    checked_on: date | None


def get_readiness(store: Store, readiness_id: int) -> Readiness:
    return records.get_record(
        store, Readiness, "audit_readiness", _COLUMNS, readiness_id, "readiness checklist"
    )


def _audit(store: Store, actor: str, action: str, readiness_id: int, detail: str) -> None:
    records.audit_change(
        store, actor, f"readiness.{action}", "audit_readiness", readiness_id, detail
    )


def open_readiness(
    store: Store,
    *,
    actor: str,
    code: str,
    accrediting_body: str,
    owner: str,
    opened_on: str,
    audit_on: str,
    note: str | None = None,
) -> Readiness:
    """Open a checklist for one assessment visit and seed its items."""
    cleaned_code = validation.require_code("code", code)
    body = validation.require_text("accrediting_body", accrediting_body, max_length=100)
    cleaned_owner = validation.require_text("owner", owner, max_length=100)
    opened = parse_date("opened_on", opened_on)
    audit_day = parse_date("audit_on", audit_on)
    if audit_day < opened:
        raise ValidationError(f"audit_on {audit_day} precedes opened_on {opened}")
    cleaned_note = validation.optional_text("note", note)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "audit_readiness", cleaned_code, "readiness checklist")
        readiness_id = records.insert_fields(
            store,
            "audit_readiness",
            {
                "code": cleaned_code,
                "accrediting_body": body,
                "owner": cleaned_owner,
                "opened_on": opened.isoformat(),
                "audit_on": audit_day.isoformat(),
                "opened_by": actor,
                "note": cleaned_note,
            },
        )
        for item_key, category, title, required in CHECKLIST:
            records.insert_fields(
                store,
                "readiness_items",
                {
                    "readiness_id": readiness_id,
                    "item_key": item_key,
                    "category": category,
                    "title": title,
                    "required": 1 if required else 0,
                },
            )
        _audit(store, actor, "open", readiness_id, cleaned_code)
    return get_readiness(store, readiness_id)
