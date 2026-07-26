"""Onboarding recovery: the call list and the losses.

Analytics describes the funnel; recovery turns it into
Monday's work. The queue ranks live tracks by lateness,
silence and remaining required work, and the abandonment
profile says where lost customers actually stopped, so the
recovery conversation starts from evidence rather than
from whoever shouted last.
"""

from statistics import median
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.onboarding import STEPS, Onboarding, list_onboardings, list_steps
from truemark.store import Store


class RecoveryRow(NamedTuple):
    code: str
    owner: str
    next_step: str
    days_overdue: int
    days_quiet: int
    required_left: int
    urgency: int
    action: str


def recovery_queue(store: Store, *, as_of: str, limit: int = 20) -> list[RecoveryRow]:
    """Live tracks in the order a recovery call should happen.

    Stall and owner reports each rank one dimension; the
    Monday call list needs them combined. Urgency weights
    lateness heaviest, then silence, then remaining required
    work, so a track that is merely new never outranks one
    that is late, quiet and still far from activation. The
    action names the concrete next move for each row.
    """
    if limit < 1 or limit > 200:
        raise ValidationError("limit must be between 1 and 200")
    day = parse_date("as_of", as_of)
    queue: list[RecoveryRow] = []
    for track in list_onboardings(store):
        if track.status != "in_progress":
            continue
        steps = list_steps(store, track.id)
        pending = [step for step in steps if step.status == "pending"]
        required_left = sum(1 for step in pending if step.required)
        settled = [step.done_on for step in steps if step.done_on is not None]
        last_touch = max(settled) if settled else track.started_on
        days_quiet = max(0, (day - last_touch).days)
        days_overdue = max(0, (day - track.target_on).days)
        urgency = days_overdue * 3 + days_quiet + required_left * 7
        if required_left == 0:
            action = "finish the track"
        elif days_overdue >= 14 and days_quiet >= 14:
            action = "escalate to owner and customer sponsor"
        elif days_quiet >= 14:
            action = "chase the customer for the next step"
        elif days_overdue:
            action = "re-plan the target date honestly"
        else:
            action = "keep the weekly rhythm"
        queue.append(
            RecoveryRow(
                code=track.code,
                owner=track.owner,
                next_step=pending[0].step_key if pending else "none",
                days_overdue=days_overdue,
                days_quiet=days_quiet,
                required_left=required_left,
                urgency=urgency,
                action=action,
            )
        )
    queue.sort(key=lambda row: (-row.urgency, row.code))
    return queue[:limit]


class AbandonmentRow(NamedTuple):
    step_key: str
    title: str
    abandoned_here: int
    share_pct: float | None
    median_days_before_leaving: float | None
    owners: str
    verdict: str


def abandonment_profile(store: Store) -> list[AbandonmentRow]:
    """Where abandoned tracks stopped, step by step.

    The funnel counts everyone; abandonment counts only
    the lost. A step where customers leave after six weeks
    is a different problem from one they leave on day two:
    the first is effort without payoff, the second is a
    promise the sales conversation should not have made.
    """
    lost = [track for track in list_onboardings(store) if track.status == "abandoned"]
    by_step: dict[str, list[tuple[Onboarding, int]]] = {}
    titles = {key: title for key, title, _required in STEPS}
    for track in lost:
        steps = list_steps(store, track.id)
        pending = [step for step in steps if step.status == "pending"]
        stopped_at = pending[0].step_key if pending else "finished-steps"
        waited = (track.finished_on - track.started_on).days if track.finished_on is not None else 0
        by_step.setdefault(stopped_at, []).append((track, waited))
    rows: list[AbandonmentRow] = []
    for step_key, entries in by_step.items():
        waits = [waited for _track, waited in entries]
        share = round(100.0 * len(entries) / len(lost), 1) if lost else None
        median_wait = float(median(waits)) if waits else None
        if share is not None and share >= 50:
            verdict = "most losses stop here"
        elif median_wait is not None and median_wait >= 42:
            verdict = "slow fade, not a refusal"
        elif median_wait is not None and median_wait <= 7:
            verdict = "leaves before starting"
        else:
            verdict = "ordinary attrition"
        rows.append(
            AbandonmentRow(
                step_key=step_key,
                title=titles.get(step_key, "All steps settled"),
                abandoned_here=len(entries),
                share_pct=share,
                median_days_before_leaving=median_wait,
                owners=", ".join(sorted({track.owner for track, _waited in entries})),
                verdict=verdict,
            )
        )
    order = {key: index for index, (key, _title, _req) in enumerate(STEPS)}
    return sorted(rows, key=lambda row: (-row.abandoned_here, order.get(row.step_key, 99)))
