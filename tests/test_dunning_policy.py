"""Dunning escalation policy and reminder schedule generation."""

from datetime import date

import pytest

from truemark import dunning
from truemark.dunning_policy import (
    DEFAULT_POLICY,
    EscalationStep,
    next_scheduled,
    reminder_schedule,
    step_for_age,
    validate_policy,
)
from truemark.errors import ValidationError


def test_default_policy_escalates_to_work_hold() -> None:
    assert [step.after_days for step in DEFAULT_POLICY] == [1, 15, 31, 60]
    assert step_for_age(0) is None
    mid = step_for_age(30)
    assert mid is not None and mid.level == 2
    final = step_for_age(90)
    assert final is not None
    assert (final.level, final.channel, final.hold_new_work) == (4, "letter", True)
    assert dunning.level_for_age(59) == 3
    assert dunning.level_for_age(60) == 4


def test_schedule_dates_from_due_date() -> None:
    schedule = reminder_schedule(date(2026, 12, 1), sent_levels=frozenset({1, 2}))
    assert [entry.send_on.isoformat() for entry in schedule] == [
        "2026-12-02",
        "2026-12-16",
        "2027-01-01",
        "2027-01-30",
    ]
    assert [entry.already_sent for entry in schedule] == [True, True, False, False]
    upcoming = next_scheduled(date(2026, 12, 1), sent_levels=frozenset({1, 2}))
    assert upcoming is not None and upcoming.action == "final_demand"
    assert next_scheduled(date(2026, 12, 1), sent_levels=frozenset({1, 2, 3, 4})) is None


def test_invalid_policies_are_refused() -> None:
    with pytest.raises(ValidationError, match="at least one"):
        validate_policy(())
    with pytest.raises(ValidationError, match="without gaps"):
        validate_policy((EscalationStep(2, 1, "email", "friendly"),))
    with pytest.raises(ValidationError, match="strictly later"):
        validate_policy(
            (
                EscalationStep(1, 10, "email", "friendly"),
                EscalationStep(2, 10, "phone", "firm"),
            )
        )
    with pytest.raises(ValidationError, match="channel"):
        validate_policy((EscalationStep(1, 1, "sms", "friendly"),))
    with pytest.raises(ValidationError, match="keep the hold"):
        validate_policy(
            (
                EscalationStep(1, 1, "email", "hold_work", hold_new_work=True),
                EscalationStep(2, 9, "letter", "legal_review"),
            )
        )
