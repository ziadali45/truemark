"""Onboarding analytics: funnel, cycle time and stalls.

The onboarding register answers where one customer stands.
Analytics answers where customers in general get stuck:
which step loses them, how long activation really takes
against the target promised, and which live tracks have
gone quiet. Everything reads the stored tracks and steps;
nothing here moves a customer, so the numbers can be argued
with in a sales review without touching the workflow.
"""

from statistics import median
from typing import NamedTuple

from truemark.onboarding import STEPS, list_onboardings
from truemark.store import Store


class FunnelRow(NamedTuple):
    position: int
    step_key: str
    title: str
    required: bool
    reached: int
    done: int
    waived: int
    pending: int
    completion_pct: float | None


def step_funnel(store: Store) -> list[FunnelRow]:
    """Per-step reach and completion across every track.

    Reached counts tracks whose step is done or waived plus
    the ones waiting on it — a step nobody has reached yet is
    not evidence about that step. Completion is done over
    reached, so an optional step everyone waives reads as
    the process question it is, not as a failure rate.
    """
    rows = store.query_all(
        "SELECT onboarding_id, position, status FROM onboarding_steps"
        " ORDER BY onboarding_id, position"
    )
    # A track reaches a step when every earlier step is settled;
    # steps are created pending up front, so a bare pending count
    # would claim every customer reached the last step on day one.
    reached: dict[int, int] = {}
    settled: dict[int, bool] = {}
    counts: dict[int, dict[str, int]] = {}
    for row in rows:
        track_id = int(row["onboarding_id"])
        position = int(row["position"])
        status = str(row["status"])
        bucket = counts.setdefault(position, {"done": 0, "waived": 0, "pending": 0})
        bucket[status] = bucket.get(status, 0) + 1
        if settled.get(track_id, True):
            reached[position] = reached.get(position, 0) + 1
        if status == "pending":
            settled[track_id] = False
    funnel: list[FunnelRow] = []
    for position, (step_key, title, required) in enumerate(STEPS, start=1):
        bucket = counts.get(position, {"done": 0, "waived": 0, "pending": 0})
        here = reached.get(position, 0)
        funnel.append(
            FunnelRow(
                position=position,
                step_key=step_key,
                title=title,
                required=required,
                reached=here,
                done=bucket["done"],
                waived=bucket["waived"],
                pending=bucket["pending"],
                completion_pct=round(100.0 * bucket["done"] / here, 1) if here else None,
            )
        )
    return funnel


class CycleTimes(NamedTuple):
    finished_tracks: int
    active_tracks: int
    abandoned_tracks: int
    median_days_to_active: float | None
    slowest_days_to_active: int | None
    fastest_days_to_active: int | None
    on_target_pct: float | None
    median_days_to_abandon: float | None


def cycle_times(store: Store) -> CycleTimes:
    """How long activation takes, and whether targets are honest.

    On-target reads finished-as-active tracks only: an
    abandoned track missing its target is a lost customer,
    not a late promise, and mixing the two flatters neither.
    """
    tracks = list_onboardings(store)
    active = []
    abandoned = []
    active_days: list[int] = []
    abandon_days: list[int] = []
    for track in tracks:
        if track.finished_on is None:
            continue
        span = (track.finished_on - track.started_on).days
        if track.status == "active":
            active.append(track)
            active_days.append(span)
        elif track.status == "abandoned":
            abandoned.append(track)
            abandon_days.append(span)
    active_days.sort()
    on_target = sum(
        1 for track in active if track.finished_on and track.finished_on <= track.target_on
    )
    return CycleTimes(
        finished_tracks=len(active) + len(abandoned),
        active_tracks=len(active),
        abandoned_tracks=len(abandoned),
        median_days_to_active=float(median(active_days)) if active_days else None,
        slowest_days_to_active=active_days[-1] if active_days else None,
        fastest_days_to_active=active_days[0] if active_days else None,
        on_target_pct=round(100.0 * on_target / len(active), 1) if active else None,
        median_days_to_abandon=float(median(abandon_days)) if abandon_days else None,
    )
