"""Onboarding outlook: who carries the next activations.

The funnel says where customers stall; the outlook says who
is carrying the live tracks and whether the cohorts behind
them activated honestly. Owner forecast names concentration
before an absence does, and cohort quality reads waiver load
beside activation rate so a fast cohort bought with waivers
is visible as exactly that.
"""

from statistics import median
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.onboarding import Onboarding, list_onboardings, list_steps, onboarding_progress
from truemark.onboarding_analytics import cycle_times
from truemark.store import Store


class OwnerForecast(NamedTuple):
    owner: str
    live_tracks: int
    expected_activations_30d: int
    overdue_targets: int
    oldest_live_days: int | None
    risk: str


def owner_forecast(store: Store, *, as_of: str) -> list[OwnerForecast]:
    """Expected activations per owner over the next 30 days.

    The lab-wide forecast hides concentration: one owner
    carrying every ready track is a single absence away from
    missing the month. Risk names that concentration.
    """
    day = parse_date("as_of", as_of)
    median_days = int(cycle_times(store).median_days_to_active or 30)
    tracks = list_onboardings(store, status="in_progress")
    owners = sorted({track.owner for track in tracks})
    rows: list[OwnerForecast] = []
    for owner in owners:
        mine = [track for track in tracks if track.owner == owner]
        expected = 0
        for track in mine:
            ready = onboarding_progress(store, track.id).pending_required == 0
            expected_in = median_days - (day - track.started_on).days
            if ready or expected_in <= 30:
                expected += 1
        oldest = max((day - track.started_on).days for track in mine) if mine else None
        overdue = sum(1 for track in mine if track.target_on < day)
        if overdue and expected == 0:
            risk = "stuck"
        elif len(mine) >= 5:
            risk = "concentrated"
        elif overdue:
            risk = "behind"
        else:
            risk = "steady"
        rows.append(
            OwnerForecast(
                owner=owner,
                live_tracks=len(mine),
                expected_activations_30d=expected,
                overdue_targets=overdue,
                oldest_live_days=oldest,
                risk=risk,
            )
        )
    rank = {"stuck": 0, "concentrated": 1, "behind": 2, "steady": 3}
    return sorted(rows, key=lambda row: (rank[row.risk], row.owner))


class CohortQuality(NamedTuple):
    cohort: str
    started: int
    active: int
    abandoned: int
    median_days_to_active: float | None
    waived_steps: int
    verdict: str


def cohort_quality(store: Store, *, limit: int = 12) -> list[CohortQuality]:
    """Monthly cohorts judged on speed and waiver load.

    Activation rate alone rewards cohorts that waived their
    way through. Quality reads median pace and waived steps
    beside the rate, so a fast cohort bought with waivers is
    visible as exactly that.
    """
    if not 1 <= limit <= 36:
        raise ValidationError("limit must be between 1 and 36")
    tracks = list_onboardings(store)
    cohorts: dict[str, list[Onboarding]] = {}
    for track in tracks:
        cohorts.setdefault(track.started_on.isoformat()[:7], []).append(track)
    rows: list[CohortQuality] = []
    for cohort in sorted(cohorts)[-limit:]:
        members = cohorts[cohort]
        active = [track for track in members if track.status == "active"]
        abandoned = [track for track in members if track.status == "abandoned"]
        paces = [
            (track.finished_on - track.started_on).days
            for track in active
            if track.finished_on is not None
        ]
        waived = sum(
            1
            for track in members
            for step in list_steps(store, track.id)
            if step.status == "waived"
        )
        if members and len(abandoned) * 2 > len(members):
            verdict = "mostly abandoned"
        elif waived > len(members):
            verdict = "waiver-heavy"
        elif active and len(active) == len(members):
            verdict = "fully active"
        else:
            verdict = "mixed"
        rows.append(
            CohortQuality(
                cohort=cohort,
                started=len(members),
                active=len(active),
                abandoned=len(abandoned),
                median_days_to_active=float(median(paces)) if paces else None,
                waived_steps=waived,
                verdict=verdict,
            )
        )
    return rows
