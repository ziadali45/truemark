"""Training-plan reporting and the skill-gap register.

The gap register reads demand from active procedures: each
instrument type demands the highest required competency any
active procedure sets for it, and every active technician
below that demand is a gap, whether or not a plan exists
yet. That makes the register a staffing question — who
cannot take this work today — rather than a training
department diary. Plans then answer the follow-up: which
gaps already have a mentor and a due date attached.
"""

from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.procedures import list_procedures
from truemark.store import Store
from truemark.technicians import list_technicians
from truemark.training_plans import (
    _PLAN_COLUMNS,
    PLAN_STATUSES,
    TrainingPlan,
    baseline_level,
    get_plan,
    plan_items,
)


def list_plans(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[TrainingPlan]:
    """Training plans by due date, optionally one status only."""
    records.validate_status("training plan", status, PLAN_STATUSES)
    plan_filter = [("status", status)]
    plan_order = "due_on, code"
    args = (store, TrainingPlan, "training_plans", _PLAN_COLUMNS, plan_filter, plan_order)
    return records.list_filtered(*args, page=(limit, offset))


class PlanProgress(NamedTuple):
    plan_id: int
    code: str
    technician_id: int
    instrument_type: str
    status: str
    baseline_level: int
    target_level: int
    current_level: int
    required_total: int
    required_done: int
    next_item: str
    score_pct: int


def plan_progress(store: Store, plan_id: int, *, as_of: str) -> PlanProgress:
    """Where one plan stands against its target on a day."""
    day = parse_date("as_of", as_of)
    plan = get_plan(store, plan_id)
    items = plan_items(store, plan_id)
    required = [item for item in items if item.required]
    done = sum(1 for item in required if item.status == "done")
    pending = [item for item in items if item.status == "pending"]
    current = baseline_level(store, plan.technician_id, plan.instrument_type, day)
    identity = (plan.id, plan.code, plan.technician_id, plan.instrument_type, plan.status)
    levels = (plan.baseline_level, plan.target_level, current, len(required), done)
    next_item = pending[0].item_key if pending else ""
    score = (100 * done // len(required)) if required else 100
    return PlanProgress(*identity, *levels, next_item, score)


class SkillGap(NamedTuple):
    technician_id: int
    technician_code: str
    instrument_type: str
    demand_level: int
    current_level: int
    gap: int
    has_open_plan: bool


def skill_gaps(store: Store, *, as_of: str) -> list[SkillGap]:
    """Active technicians below procedure demand, largest gap first.

    Inactive technicians never appear: their gaps are not
    staffing risks, and listing them would send mentors
    chasing people who no longer take bench work. A gap
    with an open plan is still listed, flagged, because
    the work cannot be assigned until the plan finishes.
    """
    day = parse_date("as_of", as_of)
    demand: dict[str, int] = {}
    for procedure in list_procedures(store, active_only=True):
        kind = procedure.instrument_type
        demand[kind] = max(demand.get(kind, 0), procedure.required_competency)
    live = list_plans(store, status="open")
    open_plans = {(plan.technician_id, plan.instrument_type) for plan in live}
    gaps: list[SkillGap] = []
    for technician in list_technicians(store):
        if not technician.active:
            continue
        for kind, demanded in sorted(demand.items()):
            current = baseline_level(store, technician.id, kind, day)
            if current >= demanded:
                continue
            gap_fields = (technician.id, technician.code, kind, demanded, current)
            has_plan = (technician.id, kind) in open_plans
            gaps.append(SkillGap(*gap_fields, demanded - current, has_plan))
    return sorted(gaps, key=lambda row: (-row.gap, row.technician_code, row.instrument_type))
