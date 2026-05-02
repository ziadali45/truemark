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
from truemark.errors import BlockedError, NotFoundError, ValidationError
from truemark.store import Store

_COLUMNS = ", ".join(
    (
        "id",
        "code",
        "accrediting_body",
        "owner",
        "status",
        "opened_on",
        "audit_on",
        "opened_by",
        "closed_on",
        "note",
    )
)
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


def list_readiness(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[Readiness]:
    """Checklists by audit date, optionally one status only."""
    records.validate_status("readiness checklist", status, ("open", "ready", "cancelled"))
    return records.list_filtered(
        store,
        Readiness,
        "audit_readiness",
        _COLUMNS,
        [("status", status)],
        "audit_on, code",
        page=(limit, offset),
    )


def list_items(store: Store, readiness_id: int) -> list[ReadinessItem]:
    """Checklist items in seeded order; the checklist must exist."""
    get_readiness(store, readiness_id)
    return records.list_filtered(
        store,
        ReadinessItem,
        "readiness_items",
        _ITEM_COLUMNS,
        [("readiness_id", readiness_id)],
        "id",
    )


def _require_open(checklist: Readiness) -> None:
    if checklist.status != "open":
        raise BlockedError(f"readiness checklist {checklist.code} is {checklist.status}")


def _find_item(store: Store, readiness_id: int, item_key: str) -> ReadinessItem:
    cleaned = validation.require_code("item_key", item_key)
    for item in list_items(store, readiness_id):
        if item.item_key == cleaned:
            return item
    raise NotFoundError(f"readiness item {cleaned!r} not found")


def _set_item(
    store: Store,
    *,
    actor: str,
    readiness_id: int,
    item_key: str,
    evidence: str,
    checked_on: str,
    target: str,
) -> ReadinessItem:
    checklist = get_readiness(store, readiness_id)
    _require_open(checklist)
    item = _find_item(store, readiness_id, item_key)
    if target == "waived" and item.required:
        raise BlockedError(f"required item {item.item_key} cannot be waived")
    if item.status != "pending":
        raise BlockedError(f"readiness item {item.item_key} is already {item.status}")
    checked = parse_date("checked_on", checked_on)
    if checked < checklist.opened_on:
        raise ValidationError(f"checked_on {checked} precedes opened_on {checklist.opened_on}")
    cleaned_evidence = validation.require_text("evidence", evidence, max_length=500)
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "readiness_items",
            item.id,
            {
                "status": target,
                "evidence": cleaned_evidence,
                "checked_by": actor,
                "checked_on": checked.isoformat(),
            },
        )
        _audit(store, actor, target, readiness_id, item.item_key)
    return _find_item(store, readiness_id, item.item_key)


def complete_item(
    store: Store,
    *,
    actor: str,
    readiness_id: int,
    item_key: str,
    checked_on: str,
    evidence: str,
) -> ReadinessItem:
    """Complete one item, naming the evidence an assessor can inspect."""
    return _set_item(
        store,
        actor=actor,
        readiness_id=readiness_id,
        item_key=item_key,
        evidence=evidence,
        checked_on=checked_on,
        target="done",
    )


def waive_item(
    store: Store,
    *,
    actor: str,
    readiness_id: int,
    item_key: str,
    reason: str,
    checked_on: str,
) -> ReadinessItem:
    """Waive an optional item with a reason; required items refuse."""
    return _set_item(
        store,
        actor=actor,
        readiness_id=readiness_id,
        item_key=item_key,
        evidence=reason,
        checked_on=checked_on,
        target="waived",
    )


class ReadinessScore(NamedTuple):
    readiness_id: int
    code: str
    status: str
    required_total: int
    required_done: int
    optional_total: int
    optional_done: int
    optional_waived: int
    pending_required: int
    score_pct: int
    blockers: tuple[str, ...]


def readiness_score(store: Store, readiness_id: int) -> ReadinessScore:
    """Completion position: required evidence first, blockers named.

    The score counts required items only. Optional items are
    reported beside it, never inside it, so waiving every
    optional item cannot inflate a readiness claim.
    """
    checklist = get_readiness(store, readiness_id)
    items = list_items(store, readiness_id)
    required = [item for item in items if item.required]
    optional = [item for item in items if not item.required]
    required_done = sum(1 for item in required if item.status == "done")
    blockers = tuple(item.item_key for item in required if item.status == "pending")
    return ReadinessScore(
        readiness_id=checklist.id,
        code=checklist.code,
        status=checklist.status,
        required_total=len(required),
        required_done=required_done,
        optional_total=len(optional),
        optional_done=sum(1 for item in optional if item.status == "done"),
        optional_waived=sum(1 for item in optional if item.status == "waived"),
        pending_required=len(blockers),
        score_pct=(100 * required_done // len(required)) if required else 100,
        blockers=blockers,
    )


def blockers(store: Store, readiness_id: int) -> list[ReadinessItem]:
    """Pending required items, in checklist order: the work that blocks ready."""
    get_readiness(store, readiness_id)
    return [
        item
        for item in list_items(store, readiness_id)
        if item.required and item.status == "pending"
    ]


def _finish(
    store: Store, actor: str, readiness_id: int, closed_on: str, note: str, target: str
) -> Readiness:
    checklist = get_readiness(store, readiness_id)
    _require_open(checklist)
    closed = parse_date("closed_on", closed_on)
    if closed < checklist.opened_on:
        raise ValidationError(f"closed_on {closed} precedes opened_on {checklist.opened_on}")
    cleaned_note = validation.require_text("note", note)
    if target == "ready":
        pending = blockers(store, readiness_id)
        if pending:
            names = ", ".join(item.item_key for item in pending)
            raise BlockedError(f"required items still pending: {names}")
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "audit_readiness",
            readiness_id,
            {"status": target, "closed_on": closed.isoformat(), "note": cleaned_note},
        )
        _audit(store, actor, target, readiness_id, cleaned_note)
    return get_readiness(store, readiness_id)


def close_readiness(
    store: Store, *, actor: str, readiness_id: int, closed_on: str, note: str
) -> Readiness:
    """Close as ready; refused while required evidence is pending."""
    return _finish(store, actor, readiness_id, closed_on, note, "ready")


def cancel_readiness(
    store: Store, *, actor: str, readiness_id: int, note: str, closed_on: str
) -> Readiness:
    """Cancel a checklist with a reason; items and evidence stay."""
    return _finish(store, actor, readiness_id, closed_on, note, "cancelled")
