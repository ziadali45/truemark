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

from truemark import records
from truemark.competencies import current_competency
from truemark.store import Store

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
