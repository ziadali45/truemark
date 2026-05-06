"""Skill-gap training plans: seeding, items, finish gate, reports.

Baselines are pinned against expiry: an assessment that
lapsed before the plan opens counts as zero, because the
technician cannot be assigned that work today however
strong the expired record looks on paper. Opening a plan
at or below the baseline is refused as not-a-gap, because
a plan that cannot fail teaches the register to lie about
development work that was never needed in the first place.
"""

from datetime import date

import pytest

from helpers import ACTOR, make_competency, make_procedure, make_technician
from truemark.errors import BlockedError, ConflictError
from truemark.store import Store
from truemark.training_plans import (
    TrainingPlanItem,
    baseline_level,
    cancel_plan,
    complete_item,
    finish_plan,
    get_plan,
    open_plan,
    plan_items,
    seeded_items,
    waive_item,
)
from truemark.training_plans_report import (
    list_plans,
    overdue_plans,
    plan_progress,
    skill_gaps,
    training_summary,
)


def _assess(store: Store, technician_id: int, level: int = 2, expires: str = "2027-01-01") -> None:
    make_competency(store, technician_id, level=level, expires_on=expires)


def test_seeded_items_grow_with_gap() -> None:
    small = [key for key, _title, _kind, _req in seeded_items(1, "caliper")]
    assert small == ["theory-course", "supervised-practice", "reassessment"]
    medium = seeded_items(2, "micrometer")
    assert [key for key, _t, _k, _r in medium] == [
        "theory-course",
        "supervised-practice",
        "guided-reading",
        "reassessment",
    ]
    assert medium[2][3] is False  # guided reading is the optional item
    large = seeded_items(4, "torque")
    assert large[0][0] == "foundation" and len(large) == 5
    assert all("torque" in title for _key, title, _kind, _req in large)


def test_baseline_is_current_assessed_level_or_zero(store: Store) -> None:
    technician = make_technician(store)
    assert baseline_level(store, technician.id, "caliper", date(2026, 6, 1)) == 0
    _assess(store, technician.id, expires="2026-12-31")
    assert baseline_level(store, technician.id, "caliper", date(2026, 6, 1)) == 2
    assert baseline_level(store, technician.id, "caliper", date(2027, 6, 1)) == 0
    assert baseline_level(store, technician.id, "micrometer", date(2026, 6, 1)) == 0


def _open(store: Store, technician_id: int, code: str = "TP-1", target: int = 4) -> int:
    plan = open_plan(
        store,
        actor=ACTOR,
        technician_id=technician_id,
        code=code,
        instrument_type="caliper",
        target_level=target,
        mentor="qa-lead",
        opened_on="2026-06-01",
        due_on="2026-12-01",
    )
    return plan.id


def test_open_plan_seeds_items_from_measured_gap(store: Store) -> None:
    technician = make_technician(store)
    _assess(store, technician.id)
    plan_id = _open(store, technician.id)
    items = plan_items(store, plan_id)
    assert [item.item_key for item in items] == [
        "theory-course",
        "supervised-practice",
        "guided-reading",
        "reassessment",
    ]
    with pytest.raises(ConflictError, match="already has open"):
        _open(store, technician.id, code="TP-2")
    with pytest.raises(BlockedError, match="not a gap"):
        _open(store, technician.id, code="TP-3", target=2)


def _complete(
    store: Store, plan_id: int, key: str, evidence: str, on: str = "2026-07-01"
) -> TrainingPlanItem:
    fields = dict(actor=ACTOR, plan_id=plan_id, item_key=key, evidence=evidence)
    return complete_item(store, done_on=on, **fields)


def test_items_complete_in_order_with_evidence(store: Store) -> None:
    technician = make_technician(store)
    _assess(store, technician.id)
    plan_id = _open(store, technician.id)
    with pytest.raises(BlockedError, match="earlier items"):
        _complete(store, plan_id, "supervised-practice", "ten supervised jobs")
    done = _complete(store, plan_id, "theory-course", "course certificate TC-9")
    assert done.status == "done" and done.evidence == "course certificate TC-9"
    with pytest.raises(BlockedError, match="cannot be waived"):
        waive_fields = dict(actor=ACTOR, plan_id=plan_id, item_key="supervised-practice")
        waive_item(store, reason="busy", done_on="2026-07-02", **waive_fields)
    _complete(store, plan_id, "supervised-practice", "mentor sign-off MS-4", on="2026-08-01")
    reading_fields = dict(actor=ACTOR, plan_id=plan_id, item_key="guided-reading")
    waived = waive_item(
        store, reason="read during theory course", done_on="2026-08-02", **reading_fields
    )
    assert waived.status == "waived"
    statuses = [item.status for item in plan_items(store, plan_id)]
    assert statuses == ["done", "done", "waived", "pending"]


def test_finish_refused_until_reassessment_reaches_target(store: Store) -> None:
    technician = make_technician(store)
    _assess(store, technician.id)
    plan_id = _open(store, technician.id)
    for key, evidence in (
        ("theory-course", "TC-9"),
        ("supervised-practice", "MS-4"),
        ("guided-reading", "read"),
        ("reassessment", "booked"),
    ):
        if key == "guided-reading":
            fields = dict(actor=ACTOR, plan_id=plan_id, item_key=key)
            waive_item(store, reason=evidence, done_on="2026-08-02", **fields)
        else:
            _complete(store, plan_id, key, evidence, on="2026-09-01")
    with pytest.raises(BlockedError, match="below target 4"):
        finish_plan(store, actor=ACTOR, plan_id=plan_id, finished_on="2026-09-02", note="done")
    make_competency(
        store, technician.id, level=4, assessed_on="2026-09-03", expires_on="2027-09-03"
    )
    finished = finish_plan(
        store, actor=ACTOR, plan_id=plan_id, finished_on="2026-09-04", note="gap closed"
    )
    assert finished.status == "completed" and finished.note == "gap closed"


def test_cancel_plan_keeps_evidence(store: Store) -> None:
    technician = make_technician(store)
    _assess(store, technician.id)
    plan_id = _open(store, technician.id, code="TP-C")
    _complete(store, plan_id, "theory-course", "TC-1")
    cancelled = cancel_plan(
        store, actor=ACTOR, plan_id=plan_id, cancelled_on="2026-08-01", note="role changed"
    )
    assert cancelled.status == "cancelled"
    assert plan_items(store, plan_id)[0].evidence == "TC-1"
    assert get_plan(store, plan_id).closed_on is not None


def test_skill_gaps_read_procedure_demand(store: Store) -> None:
    """Demand comes from procedures; plans flag, never hide, gaps."""
    make_procedure(store, code="PROC-CAL", level=4)
    technician = make_technician(store)
    _assess(store, technician.id)
    gaps = skill_gaps(store, as_of="2026-06-01")
    assert [(row.instrument_type, row.demand_level, row.gap) for row in gaps] == [("caliper", 4, 2)]
    assert gaps[0].has_open_plan is False
    plan_id = _open(store, technician.id)
    assert skill_gaps(store, as_of="2026-06-01")[0].has_open_plan is True
    progress = plan_progress(store, plan_id, as_of="2026-06-01")
    assert (progress.baseline_level, progress.current_level, progress.score_pct) == (2, 2, 0)
    assert progress.next_item == "theory-course"
    assert [plan.code for plan in list_plans(store, status="open")] == ["TP-1"]
    overdue = overdue_plans(store, as_of="2026-12-11")
    assert [(row.code, row.days_overdue, row.mentor) for row in overdue] == [
        ("TP-1", 10, "qa-lead")
    ]
    assert overdue_plans(store, as_of="2026-12-01") == []
    summary = training_summary(store, as_of="2026-12-11")
    assert (summary.open_plans, summary.overdue, summary.gaps) == (1, 1, 1)
    assert summary.gaps_with_plan == 1
