"""Skill-gap training plans: closing a measured competency gap.

A plan starts from evidence, not aspiration: the baseline is
the technician's current assessed level for the instrument
type on the day the plan opens (zero when no assessment is
in force), and the target must sit above it. Items seed by
gap size — a three-level gap starts with foundation work a
one-level gap does not need — and finish is refused until a
fresh competency assessment actually reaches the target,
so completing paperwork alone never closes a plan.
"""

from datetime import date
from typing import NamedTuple

from truemark import records, validation
from truemark.competencies import current_competency
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.store import Store
from truemark.technicians import get_technician

_PLAN_COLUMNS = (
    "id, code, technician_id, instrument_type, target_level, baseline_level,"
    " status, mentor, opened_on, due_on, opened_by, closed_on, note"
)
_ITEM_FIELDS = "id plan_id item_key title kind position required status evidence done_by done_on"
_ITEM_COLUMNS = ", ".join(_ITEM_FIELDS.split())
PLAN_STATUSES = ("open", "completed", "cancelled")


class TrainingPlan(NamedTuple):
    id: int
    code: str
    technician_id: int
    instrument_type: str
    target_level: int
    baseline_level: int
    status: str
    mentor: str
    opened_on: date
    due_on: date
    opened_by: str
    closed_on: date | None
    note: str


class TrainingPlanItem(NamedTuple):
    id: int
    plan_id: int
    item_key: str
    title: str
    kind: str
    position: int
    required: bool
    status: str
    evidence: str
    done_by: str
    done_on: date | None


def seeded_items(gap: int, instrument_type: str) -> list[tuple[str, str, str, bool]]:
    """(key, title, kind, required) rows for a gap of this size."""
    items: list[tuple[str, str, str, bool]] = []
    if gap >= 3:
        foundation = ("foundation", f"{instrument_type} foundation course", "course", True)
        items.append(foundation)
    theory = ("theory-course", f"{instrument_type} theory and uncertainty", "course", True)
    items.append(theory)
    practice_title = f"Supervised {instrument_type} calibrations"
    items.append(("supervised-practice", practice_title, "supervised", True))
    if gap >= 2:
        reading_title = f"{instrument_type} procedure and standards reading"
        items.append(("guided-reading", reading_title, "reading", False))
    reassess = ("reassessment", f"{instrument_type} competency reassessment", "assessment", True)
    items.append(reassess)
    return items


def get_plan(store: Store, plan_id: int) -> TrainingPlan:
    table = "training_plans"
    return records.get_record(store, TrainingPlan, table, _PLAN_COLUMNS, plan_id, "training plan")


def plan_items(store: Store, plan_id: int) -> list[TrainingPlanItem]:
    get_plan(store, plan_id)
    item_filter = [("plan_id", plan_id)]
    return records.list_filtered(
        store, TrainingPlanItem, "training_plan_items", _ITEM_COLUMNS, item_filter, "position"
    )


def baseline_level(store: Store, technician_id: int, instrument_type: str, on: date) -> int:
    """Assessed level in force on a day; zero when none is current."""
    current = current_competency(store, technician_id, instrument_type, on=on)
    return current.level if current is not None else 0


def open_plan(
    store: Store,
    *,
    actor: str,
    technician_id: int,
    code: str,
    instrument_type: str,
    target_level: int,
    mentor: str,
    opened_on: str,
    due_on: str,
    note: str | None = None,
) -> TrainingPlan:
    """Open a plan against the measured gap; one open plan per type.

    The mentor is named at opening because supervised
    practice without a named supervisor becomes unsupervised
    practice with better paperwork. A second open plan for
    the same type is refused: two mentors chasing one gap
    would each assume the other booked the reassessment.
    Plans for different instrument types run in parallel
    freely, since a caliper gap and a torque gap are
    different evidence, different courses, different mentors.
    """
    technician = get_technician(store, technician_id)
    if not technician.active:
        raise BlockedError(f"technician {technician.code} is inactive")
    cleaned_code = validation.require_code("code", code)
    type_text = validation.require_text("instrument_type", instrument_type, max_length=64)
    cleaned_type = type_text.lower()
    if not 1 <= target_level <= 5:
        raise ValidationError("target_level must be between 1 and 5")
    cleaned_mentor = validation.require_text("mentor", mentor, max_length=100)
    opened = parse_date("opened_on", opened_on)
    due = parse_date("due_on", due_on)
    if due < opened:
        raise ValidationError(f"due_on {due} precedes opened_on {opened}")
    cleaned_note = validation.optional_text("note", note)
    baseline = baseline_level(store, technician_id, cleaned_type, opened)
    if target_level <= baseline:
        raise BlockedError(
            f"{technician.code} already at level {baseline} for {cleaned_type}; "
            f"target {target_level} is not a gap"
        )
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "training_plans", cleaned_code, "training plan")
        existing = store.query_one(
            "SELECT code FROM training_plans WHERE technician_id = ?"
            " AND instrument_type = ? AND status = 'open'",
            (technician_id, cleaned_type),
        )
        if existing is not None:
            raise ConflictError(
                f"{technician.code} already has open {cleaned_type} plan {existing['code']}"
            )
        plan_fields = dict(
            code=cleaned_code,
            technician_id=technician_id,
            instrument_type=cleaned_type,
            target_level=target_level,
            baseline_level=baseline,
            mentor=cleaned_mentor,
            opened_on=opened.isoformat(),
            due_on=due.isoformat(),
            opened_by=actor,
            note=cleaned_note,
        )
        plan_id = records.insert_fields(store, "training_plans", plan_fields)
        gap_items = seeded_items(target_level - baseline, cleaned_type)
        for position, (key, title, kind, required) in enumerate(gap_items, start=1):
            item_fields = dict(
                plan_id=plan_id,
                item_key=key,
                title=title,
                kind=kind,
                position=position,
                required=1 if required else 0,
            )
            records.insert_fields(store, "training_plan_items", item_fields)
        detail = f"{cleaned_code}:{technician.code}:{cleaned_type} {baseline}->{target_level}"
        records.audit_change(
            store, actor, "training_plan.open", "technician", technician_id, detail
        )
    return get_plan(store, plan_id)


def _require_open_plan(store: Store, plan_id: int) -> TrainingPlan:
    plan = get_plan(store, plan_id)
    if plan.status != "open":
        raise BlockedError(f"training plan {plan.code} is {plan.status}")
    return plan


def _find_item(store: Store, plan_id: int, item_key: str) -> TrainingPlanItem:
    cleaned = validation.require_code("item_key", item_key)
    for item in plan_items(store, plan_id):
        if item.item_key == cleaned:
            return item
    raise NotFoundError(f"training plan item {cleaned!r} not found")


def _set_item(
    store: Store,
    *,
    actor: str,
    plan_id: int,
    item_key: str,
    evidence: str,
    done_on: str,
    target: str,
) -> TrainingPlanItem:
    plan = _require_open_plan(store, plan_id)
    item = _find_item(store, plan_id, item_key)
    if target == "waived" and item.required:
        raise BlockedError(f"required item {item.item_key} cannot be waived")
    if item.status != "pending":
        raise BlockedError(f"training item {item.item_key} is already {item.status}")
    earlier = [
        other.item_key
        for other in plan_items(store, plan_id)
        if other.position < item.position and other.status == "pending"
    ]
    if earlier:
        raise BlockedError(f"earlier items still pending: {', '.join(earlier)}")
    done = parse_date("done_on", done_on)
    if done < plan.opened_on:
        raise ValidationError(f"done_on {done} precedes opened_on {plan.opened_on}")
    cleaned_evidence = validation.require_text("evidence", evidence, max_length=500)
    with store.mutation(actor) as actor:
        fields = dict(
            status=target, evidence=cleaned_evidence, done_by=actor, done_on=done.isoformat()
        )
        records.update_fields(store, "training_plan_items", item.id, fields)
        detail = f"{plan.code}:{item.item_key}"
        item_action = f"training_plan.{target}"
        records.audit_change(store, actor, item_action, "technician", plan.technician_id, detail)
    return _find_item(store, plan_id, item_key)


def complete_item(
    store: Store, *, actor: str, plan_id: int, item_key: str, done_on: str, evidence: str
) -> TrainingPlanItem:
    """Complete the next item with evidence a mentor can check.

    Evidence names the artefact — a certificate number, a
    mentor sign-off, a job code — never the effort spent.
    Reassessment evidence is the new assessment itself,
    recorded through the competency register before finish.
    """
    fields = dict(actor=actor, plan_id=plan_id, item_key=item_key, evidence=evidence)
    return _set_item(store, done_on=done_on, target="done", **fields)


def waive_item(
    store: Store, *, actor: str, plan_id: int, item_key: str, reason: str, done_on: str
) -> TrainingPlanItem:
    """Waive an optional item with the reason kept as evidence.

    Guided reading is the usual waiver: a technician who
    covered the procedure text inside the theory course
    should not re-read it for the register. Required items
    — course, supervised practice, reassessment — can
    never be waived, however busy the bench schedule gets.
    """
    fields = dict(actor=actor, plan_id=plan_id, item_key=item_key, evidence=reason)
    return _set_item(store, done_on=done_on, target="waived", **fields)


def _close_plan(
    store: Store, actor: str, plan_id: int, closed_on: str, note: str, target: str
) -> TrainingPlan:
    plan = _require_open_plan(store, plan_id)
    closed = parse_date("closed_on", closed_on)
    if closed < plan.opened_on:
        raise ValidationError(f"closed_on {closed} precedes opened_on {plan.opened_on}")
    cleaned_note = validation.require_text("note", note, max_length=500)
    if target == "completed":
        pending = [
            item.item_key
            for item in plan_items(store, plan_id)
            if item.required and item.status == "pending"
        ]
        if pending:
            raise BlockedError(f"required items still pending: {', '.join(pending)}")
        reached = baseline_level(store, plan.technician_id, plan.instrument_type, closed)
        if reached < plan.target_level:
            raise BlockedError(
                f"current {plan.instrument_type} level {reached} is below "
                f"target {plan.target_level}; reassessment must reach it first"
            )
    with store.mutation(actor) as actor:
        fields = dict(status=target, closed_on=closed.isoformat(), note=cleaned_note)
        records.update_fields(store, "training_plans", plan_id, fields)
        detail = f"{plan.code}:{cleaned_note}"
        close_action = f"training_plan.{target}"
        records.audit_change(store, actor, close_action, "technician", plan.technician_id, detail)
    return get_plan(store, plan_id)


def finish_plan(
    store: Store, *, actor: str, plan_id: int, finished_on: str, note: str
) -> TrainingPlan:
    """Finish only when required items are done and target is assessed.

    The reassessment gate is the point of the plan: course
    attendance and supervised hours are inputs, and the
    assessed level is the output the laboratory can assign
    work against. Finishing on inputs alone would close
    gaps on paper while the bench still cannot staff them.
    """
    return _close_plan(store, actor, plan_id, finished_on, note, "completed")


def cancel_plan(
    store: Store, *, actor: str, plan_id: int, cancelled_on: str, note: str
) -> TrainingPlan:
    """Cancel an open plan with a reason; item evidence stays.

    Role changes and leavers cancel plans; the completed
    items remain readable so a returning technician resumes
    from evidence instead of repeating a finished course.
    """
    return _close_plan(store, actor, plan_id, cancelled_on, note, "cancelled")
