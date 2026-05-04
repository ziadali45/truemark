"""Skill-gap training plans: seeding, items, finish gate, reports.

Baselines are pinned against expiry: an assessment that
lapsed before the plan opens counts as zero, because the
technician cannot be assigned that work today however
strong the expired record looks on paper.
"""

from datetime import date

from helpers import ACTOR, make_technician
from truemark.competencies import record_competency
from truemark.store import Store
from truemark.training_plans import baseline_level, seeded_items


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
    record_competency(
        store,
        actor=ACTOR,
        technician_id=technician.id,
        instrument_type="caliper",
        level=2,
        assessed_on="2026-01-01",
        expires_on="2026-12-31",
        assessor="qa-lead",
    )
    assert baseline_level(store, technician.id, "caliper", date(2026, 6, 1)) == 2
    assert baseline_level(store, technician.id, "caliper", date(2027, 6, 1)) == 0
    assert baseline_level(store, technician.id, "micrometer", date(2026, 6, 1)) == 0
