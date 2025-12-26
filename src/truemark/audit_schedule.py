"""Scheduling audit programme entries into real internal audits.

Each planned date of a programme entry can be turned into an
internal audit whose scope is the entry's area, or linked to an
audit that already exists. The link row is the trail: outcomes
read back from the audit itself, and coverage counts a linked
completed audit exactly once. Cancelling the linked audit frees
its planned date for a replacement.
"""

from datetime import date
from typing import NamedTuple

from truemark.audit_planning import ProgrammeEntry, get_entry, planned_dates
from truemark.audits import InternalAudit, create_audit, get_audit
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.records import audit_change, from_row, insert_fields, update_fields
from truemark.store import Store
from truemark.validation import require_text


class ProgrammeLink(NamedTuple):
    id: int
    entry_id: int
    audit_id: int
    planned_on: date
    linked_by: str
    linked_on: date


def list_links(store: Store, entry_id: int) -> list[ProgrammeLink]:
    get_entry(store, entry_id)
    rows = store.query_all(
        "SELECT id, entry_id, audit_id, planned_on, linked_by, linked_on"
        " FROM audit_programme_links WHERE entry_id = ? ORDER BY planned_on",
        (entry_id,),
    )
    return [from_row(ProgrammeLink, row) for row in rows]


def _require_schedulable(entry: ProgrammeEntry, planned: date) -> None:
    if entry.status in ("cancelled", "completed"):
        raise BlockedError(f"programme entry {entry.id} is {entry.status}")
    if planned not in planned_dates(entry):
        dates = ", ".join(day.isoformat() for day in planned_dates(entry))
        raise ValidationError(f"{planned.isoformat()} is not a planned date ({dates})")


def _link_for_date(store: Store, entry_id: int, planned: date) -> ProgrammeLink | None:
    for link in list_links(store, entry_id):
        if link.planned_on == planned:
            return link
    return None


def _record_link(
    store: Store,
    *,
    actor: str,
    entry: ProgrammeEntry,
    audit: InternalAudit,
    planned: date,
    linked_on: date,
) -> ProgrammeLink:
    existing = _link_for_date(store, entry.id, planned)
    if existing is not None:
        previous = get_audit(store, existing.audit_id)
        if previous.status != "cancelled":
            raise ConflictError(f"{planned.isoformat()} already scheduled as audit {previous.code}")
        update_fields(
            store,
            "audit_programme_links",
            existing.id,
            {
                "audit_id": audit.id,
                "linked_by": actor,
                "linked_on": linked_on.isoformat(),
            },
        )
        link = existing._replace(audit_id=audit.id, linked_by=actor, linked_on=linked_on)
    else:
        link_id = insert_fields(
            store,
            "audit_programme_links",
            {
                "entry_id": entry.id,
                "audit_id": audit.id,
                "planned_on": planned.isoformat(),
                "linked_by": actor,
                "linked_on": linked_on.isoformat(),
            },
        )
        link = ProgrammeLink(link_id, entry.id, audit.id, planned, actor, linked_on)
    if entry.status == "planned":
        update_fields(store, "audit_programme_entries", entry.id, {"status": "scheduled"})
    audit_change(
        store,
        actor,
        "audit.programme_scheduled",
        "audit_programme",
        entry.id,
        f"{entry.area} {planned.isoformat()} as audit {audit.code}",
    )
    return link


def schedule_entry(
    store: Store,
    *,
    actor: str,
    entry_id: int,
    planned_on: str,
    code: str,
    lead_auditor: str,
    scheduled_on: str,
    title: str = "",
) -> ProgrammeLink:
    """Create the internal audit for one planned programme date."""
    planned = parse_date("planned_on", planned_on)
    linked_on = parse_date("scheduled_on", scheduled_on)
    with store.mutation(actor) as actor:
        entry = get_entry(store, entry_id)
        _require_schedulable(entry, planned)
        existing = _link_for_date(store, entry_id, planned)
        if existing is not None and get_audit(store, existing.audit_id).status != "cancelled":
            raise ConflictError(f"{planned_on} already scheduled for {entry.area}")
        audit = create_audit(
            store,
            actor=actor,
            code=code,
            title=title.strip() or f"{entry.area} audit {planned_on}",
            scope=entry.area,
            lead_auditor=require_text("lead_auditor", lead_auditor, max_length=120),
            planned_on=planned_on,
            branch_id=entry.branch_id,
        )
        link = _record_link(
            store, actor=actor, entry=entry, audit=audit, planned=planned, linked_on=linked_on
        )
    return link


def link_audit(
    store: Store,
    *,
    actor: str,
    entry_id: int,
    audit_id: int,
    planned_on: str,
    linked_on: str,
) -> ProgrammeLink:
    """Link an existing audit to a planned date it covers.

    The audit's scope must name the entry's area and its branch
    must match a branched entry, so a link never claims coverage
    the audit does not provide.
    """
    planned = parse_date("planned_on", planned_on)
    when = parse_date("linked_on", linked_on)
    with store.mutation(actor) as actor:
        entry = get_entry(store, entry_id)
        _require_schedulable(entry, planned)
        audit = get_audit(store, audit_id)
        if audit.status == "cancelled":
            raise BlockedError(f"audit {audit.code} is cancelled")
        if audit.scope != entry.area:
            raise ValidationError(f"audit {audit.code} scope {audit.scope!r} is not {entry.area!r}")
        if entry.branch_id is not None and audit.branch_id != entry.branch_id:
            raise ValidationError(f"audit {audit.code} is not at the entry's branch")
        clash = store.query_one(
            "SELECT entry_id FROM audit_programme_links WHERE audit_id = ?", (audit_id,)
        )
        if clash is not None:
            raise ConflictError(f"audit {audit.code} is already linked to a programme entry")
        link = _record_link(
            store, actor=actor, entry=entry, audit=audit, planned=planned, linked_on=when
        )
    return link


class ProgrammeOutcome(NamedTuple):
    planned_on: date
    audit_id: int | None
    audit_code: str
    status: str
    conclusion: str
    completed_on: date | None


def programme_outcomes(store: Store, entry_id: int) -> list[ProgrammeOutcome]:
    """One row per planned date, outcome read from the linked audit."""
    entry = get_entry(store, entry_id)
    links = {link.planned_on: link for link in list_links(store, entry_id)}
    outcomes: list[ProgrammeOutcome] = []
    for planned in planned_dates(entry):
        link = links.get(planned)
        if link is None:
            outcomes.append(ProgrammeOutcome(planned, None, "", "unscheduled", "", None))
            continue
        audit = get_audit(store, link.audit_id)
        outcomes.append(
            ProgrammeOutcome(
                planned_on=planned,
                audit_id=audit.id,
                audit_code=audit.code,
                status=audit.status,
                conclusion=audit.conclusion,
                completed_on=audit.completed_on,
            )
        )
    return outcomes


def sync_entry(store: Store, *, actor: str, entry_id: int) -> ProgrammeEntry:
    """Re-derive entry status from its linked audits' outcomes.

    Completed when every planned date has a completed audit,
    scheduled when any date is linked, planned otherwise. A
    cancelled entry stays cancelled.
    """
    with store.mutation(actor) as actor:
        entry = get_entry(store, entry_id)
        if entry.status == "cancelled":
            return entry
        outcomes = programme_outcomes(store, entry_id)
        if all(row.status == "completed" for row in outcomes):
            derived = "completed"
        elif any(row.audit_id is not None for row in outcomes):
            derived = "scheduled"
        else:
            derived = "planned"
        if derived != entry.status:
            update_fields(store, "audit_programme_entries", entry_id, {"status": derived})
            audit_change(
                store,
                actor,
                "audit.programme_status",
                "audit_programme",
                entry_id,
                f"{entry.area} {entry.status} -> {derived}",
            )
            entry = entry._replace(status=derived)
    return entry
