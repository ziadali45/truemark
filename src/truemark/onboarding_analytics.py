"""Onboarding analytics: funnel, cycle time and stalls.

The onboarding register answers where one customer stands.
Analytics answers where customers in general get stuck:
which step loses them, how long activation really takes
against the target promised, and which live tracks have
gone quiet. Everything reads the stored tracks and steps;
nothing here moves a customer, so the numbers can be argued
with in a sales review without touching the workflow.
"""

from datetime import date
from statistics import median
from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.onboarding import (
    STEPS,
    Onboarding,
    list_onboardings,
    list_steps,
    onboarding_progress,
)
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


class OwnerLoad(NamedTuple):
    owner: str
    in_progress: int
    overdue: int
    ready_to_finish: int
    active: int
    abandoned: int
    median_days_to_active: float | None


def owner_load(store: Store, *, as_of: str) -> list[OwnerLoad]:
    """Live load and track record per onboarding owner.

    Overdue and ready-to-finish sit beside the totals because
    they are the two rows an owner can change today; median
    activation time keeps a heavy-but-fast owner from reading
    the same as a light-but-slow one.
    """
    day = parse_date("as_of", as_of)
    by_owner: dict[str, list[Onboarding]] = {}
    for track in list_onboardings(store):
        by_owner.setdefault(track.owner, []).append(track)
    rows: list[OwnerLoad] = []
    for owner, tracks in sorted(by_owner.items()):
        live = [track for track in tracks if track.status == "in_progress"]
        spans = [
            (track.finished_on - track.started_on).days
            for track in tracks
            if track.status == "active" and track.finished_on is not None
        ]
        rows.append(
            OwnerLoad(
                owner=owner,
                in_progress=len(live),
                overdue=sum(1 for track in live if track.target_on < day),
                ready_to_finish=sum(
                    1
                    for track in live
                    if onboarding_progress(store, track.id).pending_required == 0
                ),
                active=sum(1 for track in tracks if track.status == "active"),
                abandoned=sum(1 for track in tracks if track.status == "abandoned"),
                median_days_to_active=float(median(spans)) if spans else None,
            )
        )
    return sorted(rows, key=lambda row: (-row.overdue, -row.in_progress, row.owner))


class StalledTrack(NamedTuple):
    code: str
    owner: str
    next_step: str
    days_quiet: int
    days_overdue: int
    bucket: str


def stall_report(store: Store, *, as_of: str, quiet_days: int = 14) -> list[StalledTrack]:
    """In-progress tracks with no step settled recently.

    Quiet is measured from the last settled step, or from the
    start when nothing has settled — a track opened a month
    ago with intake still pending is stalled, however recent
    its target date looks.
    """
    if isinstance(quiet_days, bool) or not 1 <= quiet_days <= 365:
        raise ValidationError("quiet_days must be between 1 and 365")
    day = parse_date("as_of", as_of)
    rows: list[StalledTrack] = []
    for track in list_onboardings(store, status="in_progress"):
        steps = list_steps(store, track.id)
        settled_on = [step.done_on for step in steps if step.done_on is not None]
        last_activity = max(settled_on) if settled_on else track.started_on
        quiet = (day - last_activity).days
        if quiet < quiet_days:
            continue
        pending = [step.step_key for step in steps if step.status == "pending"]
        rows.append(
            StalledTrack(
                code=track.code,
                owner=track.owner,
                next_step=pending[0] if pending else "",
                days_quiet=quiet,
                days_overdue=max(0, (day - track.target_on).days),
                bucket="overdue" if day > track.target_on else "quiet",
            )
        )
    return sorted(rows, key=lambda row: (-row.days_quiet, row.code))


class CohortRow(NamedTuple):
    cohort: str
    started: int
    active: int
    abandoned: int
    in_progress: int
    activation_pct: float | None
    median_days_to_active: float | None


def monthly_cohorts(store: Store, *, limit: int = 12) -> list[CohortRow]:
    """Tracks grouped by the month they started, newest last.

    A cohort still mostly in progress reads as unfinished,
    not failed: activation share is over tracks that have
    finished either way, so last month is not punished for
    customers who are simply mid-flight.
    """
    if isinstance(limit, bool) or not 1 <= limit <= 60:
        raise ValidationError("limit must be between 1 and 60")
    groups: dict[str, list[Onboarding]] = {}
    for track in list_onboardings(store):
        key = f"{track.started_on.year:04d}-{track.started_on.month:02d}"
        groups.setdefault(key, []).append(track)
    rows: list[CohortRow] = []
    for cohort in sorted(groups)[-limit:]:
        tracks = groups[cohort]
        active = [track for track in tracks if track.status == "active"]
        abandoned = [track for track in tracks if track.status == "abandoned"]
        spans = [
            (track.finished_on - track.started_on).days
            for track in active
            if track.finished_on is not None
        ]
        finished = len(active) + len(abandoned)
        rows.append(
            CohortRow(
                cohort=cohort,
                started=len(tracks),
                active=len(active),
                abandoned=len(abandoned),
                in_progress=sum(1 for track in tracks if track.status == "in_progress"),
                activation_pct=round(100.0 * len(active) / finished, 1) if finished else None,
                median_days_to_active=float(median(spans)) if spans else None,
            )
        )
    return rows


class StepDuration(NamedTuple):
    position: int
    step_key: str
    settled: int
    median_days: float | None
    slowest_days: int | None


def step_durations(store: Store) -> list[StepDuration]:
    """Days each step takes once it becomes the next step.

    Measured from the previous settled step (or the track
    start for intake) to this step's settled date. The step
    with the longest median is where the calendar goes, which
    is usually a different answer from where tracks stall.
    """
    starts = {track.id: track.started_on for track in list_onboardings(store)}
    rows = store.query_all(
        "SELECT onboarding_id, position, step_key, done_on FROM onboarding_steps"
        " WHERE done_on IS NOT NULL ORDER BY onboarding_id, position"
    )
    spans: dict[int, list[int]] = {}
    keys: dict[int, str] = {}
    previous: dict[int, date] = {}
    for row in rows:
        track_id = int(row["onboarding_id"])
        position = int(row["position"])
        done_on = parse_date("done_on", str(row["done_on"]))
        anchor = previous.get(track_id, starts.get(track_id))
        if anchor is not None:
            spans.setdefault(position, []).append((done_on - anchor).days)
        previous[track_id] = done_on
        keys[position] = str(row["step_key"])
    result: list[StepDuration] = []
    for position, (step_key, _title, _required) in enumerate(STEPS, start=1):
        days = sorted(spans.get(position, []))
        result.append(
            StepDuration(
                position=position,
                step_key=keys.get(position, step_key),
                settled=len(days),
                median_days=float(median(days)) if days else None,
                slowest_days=days[-1] if days else None,
            )
        )
    return result


class Bottleneck(NamedTuple):
    step_key: str
    title: str
    reached: int
    completion_pct: float | None
    median_days: float | None
    waiting: int
    verdict: str


def bottleneck_step(store: Store) -> Bottleneck | None:
    """The step where tracks wait longest or complete least.

    Score combines waiting tracks with slow median duration;
    a step everyone completes slowly and a step half the
    tracks never complete are different problems, and the
    verdict says which one this is.
    """
    funnel = {row.step_key: row for row in step_funnel(store)}
    durations = {row.step_key: row for row in step_durations(store)}
    best: Bottleneck | None = None
    best_score = -1.0
    for step_key, row in funnel.items():
        if row.reached == 0:
            continue
        waiting = row.reached - row.done - row.waived
        median_days = durations[step_key].median_days or 0.0
        score = waiting * 10 + median_days
        if score <= best_score:
            continue
        best_score = score
        if row.completion_pct is not None and row.completion_pct < 50:
            verdict = "tracks stop here: fewer than half complete it"
        elif median_days >= 14:
            verdict = "tracks pass, but slowly: median two weeks or more"
        else:
            verdict = "no severe bottleneck; this step merely leads"
        best = Bottleneck(
            step_key=step_key,
            title=row.title,
            reached=row.reached,
            completion_pct=row.completion_pct,
            median_days=durations[step_key].median_days,
            waiting=waiting,
            verdict=verdict,
        )
    return best


class ActivationForecast(NamedTuple):
    as_of: str
    in_progress: int
    ready_to_finish: int
    expected_within_30_days: int
    expected_within_90_days: int
    overdue: int
    basis: str


def activation_forecast(store: Store, *, as_of: str) -> ActivationForecast:
    """Expected activations from live tracks and median pace.

    Each live track's expected finish is its start plus the
    median days-to-active; tracks already past that estimate
    count in the 30-day bucket only when required steps are
    done, otherwise they are overdue work, not forecast.
    """
    day = parse_date("as_of", as_of)
    times = cycle_times(store)
    median_days = int(times.median_days_to_active or 30)
    within_30 = 0
    within_90 = 0
    ready = 0
    overdue = 0
    live = list_onboardings(store, status="in_progress")
    for track in live:
        progress = onboarding_progress(store, track.id)
        if progress.pending_required == 0:
            ready += 1
            within_30 += 1
            within_90 += 1
            continue
        if track.target_on < day:
            overdue += 1
        expected_in = median_days - (day - track.started_on).days
        if expected_in <= 30:
            within_30 += 1
        if expected_in <= 90:
            within_90 += 1
    return ActivationForecast(
        as_of=day.isoformat(),
        in_progress=len(live),
        ready_to_finish=ready,
        expected_within_30_days=within_30,
        expected_within_90_days=within_90,
        overdue=overdue,
        basis=f"median {median_days} days to active over {times.active_tracks} activations",
    )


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


class TargetCalibration(NamedTuple):
    promised_days: int
    finished: int
    median_actual_days: float | None
    on_target_pct: float | None
    suggested_days: int | None
    verdict: str


def target_calibration(store: Store) -> list[TargetCalibration]:
    """Promised target lengths against what activation took.

    Owner honesty judges people; calibration judges the
    promise itself. If every fourteen-day target lands in
    thirty, the fourteen-day promise should stop being
    sold, whoever owns the track. Suggested days is the
    median actual, rounded up to whole weeks.
    """
    grouped: dict[int, list[tuple[int, bool]]] = {}
    for track in list_onboardings(store):
        if track.status != "active" or track.finished_on is None:
            continue
        promised = (track.target_on - track.started_on).days
        actual = (track.finished_on - track.started_on).days
        grouped.setdefault(promised, []).append((actual, actual <= promised))
    rows: list[TargetCalibration] = []
    for promised, entries in grouped.items():
        actuals = [actual for actual, _hit in entries]
        hits = sum(1 for _actual, hit in entries if hit)
        median_actual = float(median(actuals)) if actuals else None
        suggested = None
        if median_actual is not None:
            suggested = int(-(-median_actual // 7) * 7)
        pct = round(100.0 * hits / len(entries), 1) if entries else None
        if pct is not None and pct >= 80:
            verdict = "promise is honest"
        elif pct is not None and pct >= 50:
            verdict = "promise is optimistic"
        else:
            verdict = "stop selling this target"
        rows.append(
            TargetCalibration(
                promised_days=promised,
                finished=len(entries),
                median_actual_days=median_actual,
                on_target_pct=pct,
                suggested_days=suggested,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: row.promised_days)


class WaitingAge(NamedTuple):
    step_key: str
    waiting: int
    median_wait_days: float | None
    oldest_wait_days: int | None
    owners: str
    verdict: str


def waiting_age(store: Store, *, as_of: str) -> list[WaitingAge]:
    """How long live tracks have waited at their next step.

    Bottleneck counts waiting tracks; waiting age weighs
    them by time. Three tracks waiting a day is flow, one
    track waiting two months is a customer being ignored,
    and the median keeps one ancient track from indicting
    a step that usually moves.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[str, list[tuple[int, str]]] = {}
    for track in list_onboardings(store):
        if track.status != "in_progress":
            continue
        steps = list_steps(store, track.id)
        pending = [step for step in steps if step.status == "pending"]
        if not pending:
            continue
        settled = [step.done_on for step in steps if step.done_on is not None]
        since = max(settled) if settled else track.started_on
        wait = max(0, (day - since).days)
        grouped.setdefault(pending[0].step_key, []).append((wait, track.owner))
    rows: list[WaitingAge] = []
    for step_key, entries in grouped.items():
        waits = sorted(wait for wait, _owner in entries)
        median_wait = float(median(waits)) if waits else None
        if median_wait is not None and median_wait >= 30:
            verdict = "customers wait here"
        elif waits and waits[-1] >= 60:
            verdict = "one track forgotten here"
        elif median_wait is not None and median_wait >= 14:
            verdict = "slow step"
        else:
            verdict = "moving"
        rows.append(
            WaitingAge(
                step_key=step_key,
                waiting=len(entries),
                median_wait_days=median_wait,
                oldest_wait_days=max(waits) if waits else None,
                owners=", ".join(sorted({owner for _wait, owner in entries})),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-(row.median_wait_days or 0), row.step_key))


class SlackBucket(NamedTuple):
    bucket: str
    finished: int
    share_pct: float | None
    median_slack_days: float | None
    verdict: str


def target_slack_profile(store: Store) -> list[SlackBucket]:
    """How finished tracks landed against their promised date.

    On-target share alone hides whether misses are a day
    or a month and whether early finishes cluster just
    inside the promise, which suggests sandbagged targets.
    Slack is signed days between target and finish, so a
    positive median means customers waited past the date
    they were given. Live tracks carry no verdict yet and
    are left out rather than counted as on time.
    """
    slacks = [
        (track.finished_on - track.target_on).days
        for track in list_onboardings(store)
        if track.finished_on is not None
    ]
    bands = (
        ("a week or more early", [s for s in slacks if s <= -7]),
        ("inside the final week", [s for s in slacks if -7 < s <= 0]),
        ("up to a week late", [s for s in slacks if 0 < s <= 7]),
        ("over a week late", [s for s in slacks if s > 7]),
    )
    verdicts = {
        "a week or more early": "targets may be sandbagged",
        "inside the final week": "promise kept, little to spare",
        "up to a week late": "near misses worth a nudge",
        "over a week late": "promise broken outright",
    }
    rows: list[SlackBucket] = []
    for name, values in bands:
        share = round(100.0 * len(values) / len(slacks), 1) if slacks else None
        rows.append(
            SlackBucket(
                bucket=name,
                finished=len(values),
                share_pct=share,
                median_slack_days=float(median(values)) if values else None,
                verdict=verdicts[name] if values else "no tracks landed here",
            )
        )
    return rows
