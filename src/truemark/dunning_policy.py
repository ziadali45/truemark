"""Escalation policy for overdue-invoice dunning.

The policy is data, not scattered constants: each step says how
many days past due it fires, which channel carries it, what
collection action it represents, and whether new work for the
customer is held while that step is the latest one reached.
Reminder recording and schedule generation both read this table
so the two can never disagree about when a level is earned.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark.errors import ValidationError

CHANNELS = ("email", "phone", "letter", "other")
ACTIONS = ("friendly", "firm", "final_demand", "hold_work", "legal_review")


class EscalationStep(NamedTuple):
    level: int
    after_days: int
    channel: str
    action: str
    hold_new_work: bool = False


DEFAULT_POLICY: tuple[EscalationStep, ...] = (
    EscalationStep(1, 1, "email", "friendly"),
    EscalationStep(2, 15, "email", "firm"),
    EscalationStep(3, 31, "phone", "final_demand"),
    EscalationStep(4, 60, "letter", "hold_work", hold_new_work=True),
)


def validate_policy(policy: tuple[EscalationStep, ...]) -> tuple[EscalationStep, ...]:
    """Reject policies whose steps cannot fire in a sane order."""
    if not policy:
        raise ValidationError("dunning policy needs at least one step")
    previous_days = 0
    for expected_level, step in enumerate(policy, start=1):
        if step.level != expected_level:
            raise ValidationError("dunning levels must run 1, 2, 3, ... without gaps")
        if step.after_days <= previous_days:
            raise ValidationError("dunning steps must fire on strictly later days")
        if step.channel not in CHANNELS:
            raise ValidationError(f"unknown dunning channel {step.channel!r}")
        if step.action not in ACTIONS:
            raise ValidationError(f"unknown dunning action {step.action!r}")
        previous_days = step.after_days
    holds = [step.level for step in policy if step.hold_new_work]
    if holds and holds != list(range(holds[0], policy[-1].level + 1)):
        raise ValidationError("once work is held, later steps must keep the hold")
    return policy


def step_for_age(
    days_overdue: int, policy: tuple[EscalationStep, ...] = DEFAULT_POLICY
) -> EscalationStep | None:
    """Latest step earned at this age, or None when not yet overdue."""
    earned: EscalationStep | None = None
    for step in validate_policy(policy):
        if days_overdue >= step.after_days:
            earned = step
    return earned


def level_start_days(
    policy: tuple[EscalationStep, ...] = DEFAULT_POLICY,
) -> dict[int, int]:
    return {step.level: step.after_days for step in validate_policy(policy)}


class ScheduledReminder(NamedTuple):
    level: int
    send_on: date
    channel: str
    action: str
    hold_new_work: bool
    already_sent: bool


def reminder_schedule(
    due_on: date,
    *,
    sent_levels: frozenset[int] = frozenset(),
    policy: tuple[EscalationStep, ...] = DEFAULT_POLICY,
) -> list[ScheduledReminder]:
    """Full reminder calendar for one invoice from its due date."""
    schedule: list[ScheduledReminder] = []
    for step in validate_policy(policy):
        schedule.append(
            ScheduledReminder(
                level=step.level,
                send_on=due_on + timedelta(days=step.after_days),
                channel=step.channel,
                action=step.action,
                hold_new_work=step.hold_new_work,
                already_sent=step.level in sent_levels,
            )
        )
    return schedule


def next_scheduled(
    due_on: date,
    *,
    sent_levels: frozenset[int] = frozenset(),
    policy: tuple[EscalationStep, ...] = DEFAULT_POLICY,
) -> ScheduledReminder | None:
    """First unsent step in the schedule, if any remains."""
    for entry in reminder_schedule(due_on, sent_levels=sent_levels, policy=policy):
        if not entry.already_sent:
            return entry
    return None
