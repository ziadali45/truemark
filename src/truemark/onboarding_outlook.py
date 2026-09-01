"""Onboarding outlook: who carries the next activations.

The funnel says where customers stall; the outlook says who
is carrying the live tracks and whether the cohorts behind
them activated honestly. Owner forecast names concentration
before an absence does, and cohort quality reads waiver load
beside activation rate so a fast cohort bought with waivers
is visible as exactly that.

Target honesty compares each owner's promised activation
dates with what actually happened, because a forecast is
only useful if the person making it has a record of
meaning it. Waiver analysis is read per cohort, never in
aggregate, so one difficult intake cannot hide inside a
healthy average built by easier customers.
"""

from statistics import median
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.onboarding import Onboarding, list_onboardings, list_steps, onboarding_progress
from truemark.onboarding_analytics import cycle_times, step_funnel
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


class WaiverRow(NamedTuple):
    step_key: str
    title: str
    required: bool
    settled: int
    waived: int
    waived_pct: float | None
    verdict: str


def waiver_analysis(store: Store) -> list[WaiverRow]:
    """Which steps get waived, and whether that is honest.

    A required step waived for a third of customers is not
    required in practice; either the step changes, the
    requirement changes, or the waiver needs a harder gate.
    Optional steps waived often are simply dead weight.
    """
    rows: list[WaiverRow] = []
    for funnel in step_funnel(store):
        settled = funnel.done + funnel.waived
        waived_pct = round(100.0 * funnel.waived / settled, 1) if settled else None
        if funnel.required and (waived_pct or 0) >= 25:
            verdict = "required in name only"
        elif not funnel.required and (waived_pct or 0) >= 50:
            verdict = "candidate to drop"
        elif funnel.waived:
            verdict = "waivers look exceptional"
        else:
            verdict = "never waived"
        rows.append(
            WaiverRow(
                step_key=funnel.step_key,
                title=funnel.title,
                required=funnel.required,
                settled=settled,
                waived=funnel.waived,
                waived_pct=waived_pct,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-(row.waived_pct or 0), row.step_key))


class OwnerHonesty(NamedTuple):
    owner: str
    finished: int
    on_target: int
    on_target_pct: float | None
    median_slip_days: float | None
    verdict: str


def owner_target_honesty(store: Store) -> list[OwnerHonesty]:
    """Finished tracks per owner against the promised target.

    Cycle time judges the process; honesty judges the promise.
    An owner whose tracks always slip a fortnight is setting
    targets sales cannot use, whatever the median pace says.
    """
    owners: dict[str, list[Onboarding]] = {}
    for track in list_onboardings(store):
        if track.status in ("active", "abandoned") and track.finished_on is not None:
            owners.setdefault(track.owner, []).append(track)
    rows: list[OwnerHonesty] = []
    for owner, tracks in owners.items():
        slips = [
            (track.finished_on - track.target_on).days
            for track in tracks
            if track.finished_on is not None
        ]
        on_target = sum(1 for slip in slips if slip <= 0)
        pct = round(100.0 * on_target / len(tracks), 1) if tracks else None
        if pct is not None and pct >= 80:
            verdict = "targets trustworthy"
        elif pct is not None and pct >= 50:
            verdict = "targets optimistic"
        else:
            verdict = "targets not credible"
        rows.append(
            OwnerHonesty(
                owner=owner,
                finished=len(tracks),
                on_target=on_target,
                on_target_pct=pct,
                median_slip_days=float(median(slips)) if slips else None,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.on_target_pct is None, row.on_target_pct or 0))
