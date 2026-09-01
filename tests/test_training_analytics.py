"""Training analytics: providers, outcomes, recency, gaps."""

from helpers import ACTOR, make_technician
from truemark.store import Store
from truemark.training import record_training
from truemark.training_analytics import (
    certificate_gaps,
    course_outcomes,
    hours_concentration,
    provider_mix,
    training_recency,
)


def train(
    store: Store,
    technician_id: int,
    *,
    course: str = "Pressure Basics",
    provider: str = "Acme Training",
    completed_on: str = "2026-06-01",
    hours: float = 8.0,
    outcome: str = "pass",
    certificate_ref: str = "",
) -> None:
    record_training(
        store,
        actor=ACTOR,
        technician_id=technician_id,
        course=course,
        completed_on=completed_on,
        hours=hours,
        outcome=outcome,
        provider=provider,
        certificate_ref=certificate_ref,
    )


def test_provider_course_and_gaps(store: Store) -> None:
    tech = make_technician(store, code="T01", level=3)
    train(store, tech.id)
    train(store, tech.id, outcome="fail", completed_on="2026-07-01")
    mix = provider_mix(store)
    assert mix[0].provider == "Acme Training"
    assert mix[0].pass_pct == 50.0
    assert mix[0].hours == 16.0
    outcomes = course_outcomes(store)
    assert outcomes[0].attempts == 2
    assert outcomes[0].pass_pct == 50.0
    gaps = certificate_gaps(store)
    assert gaps[0].missing_certificate_ref == 1
    assert gaps[0].verdict == "no certificates on file"


def test_recency_and_concentration(store: Store) -> None:
    stale = make_technician(store, code="T01", level=3)
    fresh = make_technician(store, code="T02", level=2)
    train(store, stale.id, completed_on="2024-01-01", hours=40.0)
    train(store, fresh.id, completed_on="2026-11-01", hours=8.0)
    recency = training_recency(store, as_of="2026-12-01")
    assert recency[0].technician_id == stale.id
    assert recency[0].verdict == "untrained for two years"
    concentration = hours_concentration(store)
    assert concentration[0].technician_id == stale.id
    assert concentration[0].total_hours == 40.0


def test_provider_course_recency_branches(store: Store) -> None:
    tech = make_technician(store, code="T01", level=3)
    train(store, tech.id, provider="", outcome="attended", completed_on="2026-11-01")
    train(
        store,
        tech.id,
        course="Hard Course",
        provider="Strict School",
        outcome="fail",
        completed_on="2026-11-02",
    )
    train(
        store,
        tech.id,
        course="Hard Course",
        outcome="fail",
        provider="Strict School",
        completed_on="2026-11-03",
        hours=6,
    )
    train(
        store,
        tech.id,
        course="Hard Course",
        provider="Strict School",
        outcome="pass",
        completed_on="2026-11-04",
        certificate_ref="CERT-9",
    )
    mix = {row.provider: row for row in provider_mix(store)}
    assert mix["(unrecorded)"].verdict == "provider not recorded"
    assert mix["Strict School"].verdict == "trainees rarely pass"
    outcomes = {row.course: row for row in course_outcomes(store)}
    assert outcomes["Hard Course"].verdict == "course defeats its trainees"
    assert outcomes["Pressure Basics"].verdict == "attendance only"
    recency = training_recency(store, as_of="2026-12-01")
    assert recency[0].verdict == "currently trained"
    gaps = {row.course: row for row in certificate_gaps(store)}
    assert gaps["Hard Course"].verdict == "fully evidenced"


def test_nobody_passed_and_stale_recency(store: Store) -> None:
    tech = make_technician(store, code="T01", level=2)
    train(
        store,
        tech.id,
        course="Safety Refresher",
        provider="Internal",
        outcome="fail",
        completed_on="2023-01-01",
    )
    outcomes = {row.course: row for row in course_outcomes(store)}
    assert outcomes["Safety Refresher"].verdict == "nobody has passed yet"
    recency = training_recency(store, as_of="2026-06-01")
    assert recency[0].verdict == "untrained for two years"
    mix = {row.provider: row for row in provider_mix(store)}
    assert mix["Internal"].verdict == "trainees rarely pass"


def test_token_training_and_paperwork_gaps(store: Store) -> None:
    tech = make_technician(store, code="T01", level=2)
    train(
        store,
        tech.id,
        course="Short Briefing",
        provider="Internal",
        outcome="pass",
        completed_on="2026-05-01",
        hours=1,
    )
    train(
        store,
        tech.id,
        course="Short Briefing",
        outcome="pass",
        provider="Internal",
        completed_on="2026-05-02",
        hours=2,
        certificate_ref="CERT-1",
    )
    recency = training_recency(store, as_of="2026-06-01")
    assert recency[0].verdict == "token training only"
    gaps = {row.course: row for row in certificate_gaps(store)}
    assert gaps["Short Briefing"].verdict == "paperwork gaps"
    outcomes = {row.course: row for row in course_outcomes(store)}
    assert outcomes["Short Briefing"].verdict == "ordinary outcomes"


def test_one_provider_and_no_certificates(store: Store) -> None:
    tech = make_technician(store, code="T01", level=2)
    for day in ("2026-05-01", "2026-05-02", "2026-05-03"):
        train(store, tech.id, provider="Main School", completed_on=day)
    train(store, tech.id, provider="Side School", completed_on="2026-05-04")
    mix = {row.provider: row for row in provider_mix(store)}
    assert mix["Main School"].verdict == "one provider carries training"
    gaps = {row.course: row for row in certificate_gaps(store)}
    assert gaps["Pressure Basics"].verdict == "no certificates on file"
    concentration = hours_concentration(store)
    assert concentration[0].verdict == "ordinary share"


def test_overdue_and_concentrated_training(store: Store) -> None:
    first = make_technician(store, code="T01", level=3)
    second = make_technician(store, code="T02", level=2)
    third = make_technician(store, code="T03", level=2)
    train(store, first.id, completed_on="2024-06-01", hours=40)
    train(store, second.id, completed_on="2026-05-01", hours=4)
    train(store, third.id, completed_on="2026-05-01", hours=4)
    recency = {row.technician_id: row for row in training_recency(store, as_of="2026-06-01")}
    assert recency[first.id].verdict == "training overdue"
    concentration = {row.technician_id: row for row in hours_concentration(store)}
    assert concentration[first.id].verdict == "training concentrated here"
