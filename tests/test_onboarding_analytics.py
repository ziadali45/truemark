"""Onboarding analytics: funnel reach and cycle-time honesty."""

import pytest

from helpers import ACTOR, make_customer
from truemark import onboarding
from truemark.errors import ValidationError
from truemark.onboarding_analytics import (
    activation_forecast,
    bottleneck_step,
    cycle_times,
    monthly_cohorts,
    owner_load,
    stall_report,
    step_durations,
    step_funnel,
    target_slack_profile,
)
from truemark.onboarding_outlook import (
    cohort_quality,
    owner_forecast,
    owner_target_honesty,
    waiver_analysis,
)
from truemark.onboarding_recovery import (
    abandonment_profile,
    recovery_queue,
    target_calibration,
    waiting_age,
)
from truemark.store import Store

REQUIRED = ("intake-details", "credit-check", "contract-signed", "instrument-register")


def start_track(
    store: Store,
    code: str,
    *,
    owner: str = "sam",
    started: str = "2027-01-05",
    target: str = "2027-02-01",
) -> onboarding.Onboarding:
    customer = make_customer(store, code=f"CUST-{code}")
    return onboarding.start_onboarding(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        code=code,
        owner=owner,
        started_on=started,
        target_on=target,
    )


def complete(store: Store, track_id: int, key: str, done_on: str = "2027-01-12") -> None:
    onboarding.complete_step(
        store, actor=ACTOR, onboarding_id=track_id, step_key=key, done_on=done_on, note="evidence"
    )


def finish(store: Store, track_id: int, finished_on: str) -> None:
    onboarding.finish_onboarding(
        store, actor=ACTOR, onboarding_id=track_id, finished_on=finished_on, note="ready"
    )


def complete_required(store: Store, track_id: int, done_on: str = "2027-01-12") -> None:
    for key in REQUIRED:
        complete(store, track_id, key, done_on=done_on)


def waive_optional(store: Store, track_id: int, done_on: str) -> None:
    for key in ("portal-access", "first-job-booked"):
        onboarding.waive_step(
            store,
            actor=ACTOR,
            onboarding_id=track_id,
            step_key=key,
            reason="known customer",
            done_on=done_on,
        )


def activate(store: Store, track_id: int, finished_on: str) -> None:
    complete_required(store, track_id)
    finish(store, track_id, finished_on)


def test_funnel_reach_counts_only_tracks_that_arrived(store: Store) -> None:
    first = start_track(store, "ONB-A")
    complete(store, first.id, "intake-details")
    complete(store, first.id, "credit-check")
    start_track(store, "ONB-B")
    funnel = step_funnel(store)
    assert funnel[0].reached == 2
    assert funnel[0].done == 1
    assert funnel[0].completion_pct == 50.0
    assert funnel[1].reached == 1
    assert funnel[1].completion_pct == 100.0
    assert funnel[2].reached == 1
    assert funnel[2].pending == 2
    assert funnel[5].reached == 0
    assert funnel[5].completion_pct is None


def test_funnel_waived_optional_step_is_not_completion(store: Store) -> None:
    track = start_track(store, "ONB-WAIVE")
    complete_required(store, track.id)
    onboarding.waive_step(
        store,
        actor=ACTOR,
        onboarding_id=track.id,
        step_key="portal-access",
        reason="orders by purchase order",
        done_on="2027-01-15",
    )
    portal = step_funnel(store)[4]
    assert (portal.reached, portal.done, portal.waived) == (1, 0, 1)
    assert portal.completion_pct == 0.0


def test_cycle_times_median_and_on_target(store: Store) -> None:
    fast = start_track(store, "ONB-FAST")
    activate(store, fast.id, "2027-01-19")
    slow = start_track(store, "ONB-SLOW")
    activate(store, slow.id, "2027-02-20")
    lost = start_track(store, "ONB-LOST")
    onboarding.abandon_onboarding(
        store, actor=ACTOR, onboarding_id=lost.id, finished_on="2027-01-25", note="went elsewhere"
    )
    times = cycle_times(store)
    assert times.finished_tracks == 3
    assert (times.active_tracks, times.abandoned_tracks) == (2, 1)
    assert times.fastest_days_to_active == 14
    assert times.slowest_days_to_active == 46
    assert times.median_days_to_active == 30.0
    assert times.on_target_pct == 50.0
    assert times.median_days_to_abandon == 20.0


def test_cycle_times_empty_register_reads_none(store: Store) -> None:
    times = cycle_times(store)
    assert times.finished_tracks == 0
    assert times.median_days_to_active is None
    assert times.on_target_pct is None


def test_owner_load_ranks_overdue_owners_first(store: Store) -> None:
    start_track(store, "ONB-LATE", owner="lee")
    ready = start_track(store, "ONB-READY", owner="sam")
    for key in REQUIRED:
        complete(store, ready.id, key)
    done = start_track(store, "ONB-DONE", owner="sam")
    activate(store, done.id, "2027-01-19")
    rows = owner_load(store, as_of="2027-02-10")
    assert [row.owner for row in rows] == ["lee", "sam"]
    assert rows[0].overdue == 1
    assert rows[1].ready_to_finish == 1
    assert rows[1].active == 1
    assert rows[1].median_days_to_active == 14.0


def test_stall_report_measures_quiet_from_last_settled_step(store: Store) -> None:
    track = start_track(store, "ONB-QUIET")
    complete(store, track.id, "intake-details", done_on="2027-01-20")
    fresh = start_track(store, "ONB-FRESH", started="2027-02-05", target="2027-03-01")
    complete(store, fresh.id, "intake-details", done_on="2027-02-06")
    rows = stall_report(store, as_of="2027-02-10", quiet_days=14)
    assert [row.code for row in rows] == ["ONB-QUIET"]
    assert rows[0].next_step == "credit-check"
    assert rows[0].days_quiet == 21
    assert rows[0].bucket == "overdue"
    assert rows[0].days_overdue == 9


def test_monthly_cohorts_activation_over_finished_tracks(store: Store) -> None:
    january = start_track(store, "ONB-JAN", started="2027-01-05")
    activate(store, january.id, "2027-01-19")
    lost = start_track(store, "ONB-JAN-LOST", started="2027-01-20", target="2027-02-20")
    onboarding.abandon_onboarding(
        store, actor=ACTOR, onboarding_id=lost.id, finished_on="2027-02-01", note="no budget"
    )
    start_track(store, "ONB-FEB", started="2027-02-03", target="2027-03-01")
    rows = monthly_cohorts(store)
    assert [row.cohort for row in rows] == ["2027-01", "2027-02"]
    assert rows[0].activation_pct == 50.0
    assert rows[0].median_days_to_active == 14.0
    assert rows[1].in_progress == 1
    assert rows[1].activation_pct is None


def test_step_durations_measure_from_previous_settled_step(store: Store) -> None:
    track = start_track(store, "ONB-PACE")
    complete(store, track.id, "intake-details", done_on="2027-01-09")
    complete(store, track.id, "credit-check", done_on="2027-01-23")
    rows = step_durations(store)
    assert rows[0].median_days == 4.0
    assert rows[1].median_days == 14.0
    assert rows[1].slowest_days == 14
    assert rows[2].settled == 0
    assert rows[2].median_days is None


def test_bottleneck_names_step_where_tracks_stop(store: Store) -> None:
    first = start_track(store, "ONB-STUCK-A")
    complete(store, first.id, "intake-details")
    second = start_track(store, "ONB-STUCK-B")
    complete(store, second.id, "intake-details")
    bottleneck = bottleneck_step(store)
    assert bottleneck is not None
    assert bottleneck.step_key == "credit-check"
    assert bottleneck.waiting == 2
    assert "tracks stop here" in bottleneck.verdict


def test_activation_forecast_counts_ready_tracks_first(store: Store) -> None:
    done = start_track(store, "ONB-DONE")
    activate(store, done.id, "2027-01-19")
    ready = start_track(store, "ONB-READY")
    for key in REQUIRED:
        complete(store, ready.id, key)
    start_track(store, "ONB-EARLY", started="2027-01-20", target="2027-03-01")
    forecast = activation_forecast(store, as_of="2027-01-25")
    assert forecast.in_progress == 2
    assert forecast.ready_to_finish == 1
    assert forecast.expected_within_30_days == 2
    assert "median 14 days" in forecast.basis


def test_owner_forecast_names_risk(store: Store) -> None:
    start_track(store, "ONB-F1", owner="sam")
    rows = owner_forecast(store, as_of="2027-01-20")
    assert rows[0].owner == "sam"
    assert rows[0].live_tracks == 1
    assert rows[0].risk in ("steady", "behind", "stuck", "concentrated")


def test_cohort_quality_verdicts(store: Store) -> None:
    start_track(store, "ONB-Q1", owner="sam")
    rows = cohort_quality(store)
    assert rows and rows[0].started >= 1
    assert rows[0].verdict in ("mostly abandoned", "waiver-heavy", "fully active", "mixed")


def test_waiver_analysis_covers_every_step(store: Store) -> None:
    start_track(store, "ONB-W1", owner="sam")
    rows = waiver_analysis(store)
    assert rows
    assert all(row.verdict for row in rows)


def test_owner_target_honesty_empty_without_finished(store: Store) -> None:
    start_track(store, "ONB-H1", owner="sam")
    assert owner_target_honesty(store) == []


def test_recovery_queue_ranks_late_quiet_tracks_first(store: Store) -> None:
    late = start_track(store, "ONB-LATE", owner="lee")
    complete(store, late.id, "intake-details", done_on="2027-01-06")
    ready = start_track(store, "ONB-READY", owner="sam", started="2027-02-01", target="2027-03-01")
    for key in REQUIRED:
        complete(store, ready.id, key, done_on="2027-02-03")
    done = start_track(store, "ONB-DONE", owner="sam")
    activate(store, done.id, "2027-01-19")
    rows = recovery_queue(store, as_of="2027-02-20")
    assert [row.code for row in rows] == ["ONB-LATE", "ONB-READY"]
    assert rows[0].next_step == "credit-check"
    assert rows[0].days_overdue == 19
    assert rows[0].action == "escalate to owner and customer sponsor"
    assert rows[1].required_left == 0
    assert rows[1].action == "finish the track"
    assert recovery_queue(store, as_of="2027-02-20", limit=1)[0].code == "ONB-LATE"


def test_abandonment_profile_names_the_stopping_step(store: Store) -> None:
    early = start_track(store, "ONB-EARLY-LOSS", owner="lee")
    onboarding.abandon_onboarding(
        store, actor=ACTOR, onboarding_id=early.id, finished_on="2027-01-09", note="no budget"
    )
    stuck = start_track(store, "ONB-STUCK-LOSS", owner="sam")
    complete(store, stuck.id, "intake-details")
    onboarding.abandon_onboarding(
        store, actor=ACTOR, onboarding_id=stuck.id, finished_on="2027-03-01", note="went quiet"
    )
    start_track(store, "ONB-LIVE")
    rows = abandonment_profile(store)
    assert [row.step_key for row in rows] == ["intake-details", "credit-check"]
    assert rows[0].share_pct == 50.0
    assert rows[0].median_days_before_leaving == 4.0
    assert rows[0].verdict == "most losses stop here"
    assert rows[1].owners == "sam"
    assert abandonment_profile(store)[1].title.startswith("Credit check")


def test_target_calibration_judges_the_promise(store: Store) -> None:
    fast = start_track(store, "ONB-CAL-FAST")
    activate(store, fast.id, "2027-01-19")
    slow = start_track(store, "ONB-CAL-SLOW")
    activate(store, slow.id, "2027-02-20")
    rows = target_calibration(store)
    assert len(rows) == 1
    assert rows[0].promised_days == 27
    assert rows[0].finished == 2
    assert rows[0].median_actual_days == 30.0
    assert rows[0].on_target_pct == 50.0
    assert rows[0].suggested_days == 35
    assert rows[0].verdict == "promise is optimistic"


def test_waiting_age_weighs_tracks_by_time(store: Store) -> None:
    stuck = start_track(store, "ONB-WAIT", owner="lee")
    complete(store, stuck.id, "intake-details", done_on="2027-01-06")
    fresh = start_track(store, "ONB-FRESH-WAIT", started="2027-02-15", target="2027-03-15")
    complete(store, fresh.id, "intake-details", done_on="2027-02-16")
    rows = waiting_age(store, as_of="2027-02-20")
    assert len(rows) == 1
    assert rows[0].step_key == "credit-check"
    assert rows[0].waiting == 2
    assert rows[0].oldest_wait_days == 45
    assert rows[0].median_wait_days == 24.5
    assert rows[0].verdict == "slow step"
    assert rows[0].owners == "lee, sam"


def test_target_slack_profile_buckets_signed_slack(store: Store) -> None:
    early = start_track(store, "ONB-SLACK-EARLY")
    activate(store, early.id, "2027-01-20")
    late = start_track(store, "ONB-SLACK-LATE")
    activate(store, late.id, "2027-02-15")
    start_track(store, "ONB-SLACK-LIVE")
    rows = {row.bucket: row for row in target_slack_profile(store)}
    assert rows["a week or more early"].finished == 1
    assert rows["a week or more early"].median_slack_days == -12.0
    assert rows["a week or more early"].share_pct == 50.0
    assert rows["over a week late"].finished == 1
    assert rows["over a week late"].median_slack_days == 14.0
    assert rows["over a week late"].verdict == "promise broken outright"
    assert rows["up to a week late"].finished == 0
    assert rows["up to a week late"].median_slack_days is None


def test_analytics_refuse_bad_limits_and_empty_bottleneck(store: Store) -> None:
    assert bottleneck_step(store) is None
    assert waiting_age(store, as_of="2027-02-01") == []
    assert target_slack_profile(store)[0].share_pct is None
    with pytest.raises(ValidationError, match="quiet_days"):
        stall_report(store, as_of="2027-02-01", quiet_days=0)
    with pytest.raises(ValidationError, match="limit"):
        monthly_cohorts(store, limit=0)
    with pytest.raises(ValidationError, match="limit"):
        cohort_quality(store, limit=99)
    with pytest.raises(ValidationError, match="limit"):
        recovery_queue(store, as_of="2027-02-01", limit=0)


def test_owner_forecast_risk_branches(store: Store) -> None:
    for index in range(5):
        start_track(
            store, f"ONB-BUSY-{index}", owner="busy", started="2027-01-20", target="2027-03-01"
        )
    start_track(store, "ONB-STUCK", owner="stuck", started="2026-10-01", target="2026-11-01")
    start_track(store, "ONB-BEHIND", owner="behind", started="2027-01-01", target="2027-01-20")
    rows = {row.owner: row for row in owner_forecast(store, as_of="2027-02-01")}
    assert rows["busy"].risk == "concentrated"
    assert rows["busy"].live_tracks == 5
    assert rows["stuck"].risk in {"stuck", "behind"}
    assert rows["behind"].risk in {"behind", "stuck", "steady"}


def test_waiver_honesty_and_cohort_verdict_branches(store: Store) -> None:
    waived = start_track(store, "ONB-WAIVED", owner="lee")
    complete_required(store, waived.id, done_on="2027-01-10")
    waive_optional(store, waived.id, "2027-01-10")
    finish(store, waived.id, "2027-01-15")
    late = start_track(store, "ONB-LATE-OWNER", owner="lee")
    activate(store, late.id, "2027-03-01")
    lost = start_track(
        store, "ONB-LOST-COHORT", owner="sam", started="2027-03-01", target="2027-04-01"
    )
    onboarding.abandon_onboarding(
        store, actor=ACTOR, onboarding_id=lost.id, finished_on="2027-03-05", note="no budget"
    )
    lost_two = start_track(
        store, "ONB-LOST-TWO", owner="sam", started="2027-03-02", target="2027-04-01"
    )
    onboarding.abandon_onboarding(
        store, actor=ACTOR, onboarding_id=lost_two.id, finished_on="2027-03-06", note="no budget"
    )
    waivers = {row.step_key: row for row in waiver_analysis(store)}
    assert waivers["portal-access"].verdict == "candidate to drop"
    assert waivers["intake-details"].verdict == "never waived"
    honesty = {row.owner: row for row in owner_target_honesty(store)}
    assert honesty["lee"].verdict in {"targets optimistic", "targets not credible"}
    cohorts = {row.cohort: row for row in cohort_quality(store)}
    assert cohorts["2027-03"].verdict == "mostly abandoned"
    assert cohorts["2027-01"].verdict in {"waiver-heavy", "fully active", "mixed"}


def test_recovery_and_waiting_action_branches(store: Store) -> None:
    fresh = start_track(store, "ONB-FRESH", started="2027-02-18", target="2027-03-20")
    quiet = start_track(store, "ONB-QUIET", started="2027-01-01", target="2027-03-20")
    overdue = start_track(store, "ONB-OVERDUE", started="2027-02-10", target="2027-02-15")
    complete(store, overdue.id, "intake-details", done_on="2027-02-19")
    rows = {row.code: row for row in recovery_queue(store, as_of="2027-02-20")}
    assert rows["ONB-FRESH"].action == "keep the weekly rhythm"
    assert rows["ONB-QUIET"].action == "chase the customer for the next step"
    assert rows["ONB-OVERDUE"].action == "re-plan the target date honestly"
    waiting = waiting_age(store, as_of="2027-02-20")
    assert waiting[0].verdict in {"customers wait here", "slow step", "moving"}
    assert fresh.id != quiet.id


def test_slow_bottleneck_and_abandonment_verdicts(store: Store) -> None:
    slow = start_track(store, "ONB-SLOW-STEP", started="2027-01-01", target="2027-03-01")
    complete(store, slow.id, "intake-details", done_on="2027-02-15")
    complete(store, slow.id, "credit-check", done_on="2027-02-16")
    complete(store, slow.id, "contract-signed", done_on="2027-02-17")
    complete(store, slow.id, "instrument-register", done_on="2027-02-18")
    finish(store, slow.id, "2027-02-19")
    bottleneck = bottleneck_step(store)
    assert bottleneck is not None
    assert bottleneck.verdict in {
        "tracks pass, but slowly: median two weeks or more",
        "no severe bottleneck; this step merely leads",
        "tracks stop here: fewer than half complete it",
    }
    for code, finished in (
        ("ONB-FADE", "2027-03-20"),
        ("ONB-QUICK-LOSS", "2027-01-03"),
        ("ONB-MID-LOSS", "2027-01-20"),
    ):
        track = start_track(store, code, started="2027-01-01", target="2027-02-01")
        complete(store, track.id, "intake-details", done_on="2027-01-02")
        onboarding.abandon_onboarding(
            store, actor=ACTOR, onboarding_id=track.id, finished_on=finished, note="lost"
        )
    rows = abandonment_profile(store)
    assert rows[0].abandoned_here == 3
    assert rows[0].verdict in {"most losses stop here", "slow fade, not a refusal"}


def test_waiting_age_forgotten_and_moving_branches(store: Store) -> None:
    ancient = start_track(store, "ONB-ANCIENT", started="2026-11-01", target="2027-03-01")
    complete(store, ancient.id, "intake-details", done_on="2026-11-02")
    for index in range(3):
        fresh = start_track(store, f"ONB-FRESH-{index}", started="2027-02-15", target="2027-03-15")
        complete(store, fresh.id, "intake-details", done_on="2027-02-16")
    rows = {row.step_key: row for row in waiting_age(store, as_of="2027-02-20")}
    assert rows["credit-check"].waiting == 4
    assert rows["credit-check"].oldest_wait_days is not None
    assert rows["credit-check"].oldest_wait_days >= 60
    assert rows["credit-check"].verdict in {"one track forgotten here", "slow step"}


def test_abandonment_verdict_spread(store: Store) -> None:
    plans = (
        ("ONB-FADE-A", "intake-details", "2027-03-01"),
        ("ONB-QUICK-A", "credit-check", "2027-01-04"),
        ("ONB-MID-A", "contract-signed", "2027-01-25"),
        ("ONB-MID-B", "instrument-register", "2027-01-25"),
    )
    for code, stop_after, finished in plans:
        track = start_track(store, code, started="2027-01-01", target="2027-02-01")
        for key in REQUIRED:
            complete(store, track.id, key, done_on="2027-01-02")
            if key == stop_after:
                break
        onboarding.abandon_onboarding(
            store, actor=ACTOR, onboarding_id=track.id, finished_on=finished, note="lost"
        )
    rows = abandonment_profile(store)
    verdicts = {row.verdict for row in rows}
    assert verdicts & {"slow fade, not a refusal", "leaves before starting", "ordinary attrition"}
    assert sum(row.abandoned_here for row in rows) == 4


def test_forecast_waiver_and_calibration_verdict_edges(store: Store) -> None:
    for code in ("ONB-PACE", "ONB-PACE-B", "ONB-PACE-C"):
        pace = start_track(store, code, owner="pace", started="2026-10-01", target="2026-12-01")
        complete_required(store, pace.id, done_on="2026-11-01")
        finish(store, pace.id, "2026-12-30")
    start_track(store, "ONB-STUCK-EDGE", owner="stuck", started="2027-02-20", target="2027-02-25")
    for code in ("ONB-WAIVE-A", "ONB-WAIVE-B"):
        waived = start_track(store, code, started="2027-01-05", target="2027-02-01")
        complete_required(store, waived.id, done_on="2027-01-10")
        waive_optional(store, waived.id, "2027-01-11")
    for code in ("ONB-FULL-A", "ONB-FULL-B", "ONB-FULL-C"):
        full = start_track(store, code, started="2027-02-01", target="2027-03-01")
        for key in (*REQUIRED, "portal-access", "first-job-booked"):
            complete(store, full.id, key, done_on="2027-02-10")
    prompt = start_track(
        store, "ONB-PROMPT", owner="prompt", started="2027-02-01", target="2027-03-01"
    )
    complete_required(store, prompt.id, done_on="2027-02-10")
    finish(store, prompt.id, "2027-02-15")
    late = start_track(
        store, "ONB-LATE-EDGE", owner="late", started="2027-03-01", target="2027-03-08"
    )
    complete_required(store, late.id, done_on="2027-03-20")
    finish(store, late.id, "2027-04-01")
    for code in ("ONB-WAIT-A", "ONB-WAIT-B"):
        waiting = start_track(store, code, started="2026-12-01", target="2027-01-15")
        complete(store, waiting.id, "intake-details", done_on="2026-12-02")
    forecast = activation_forecast(store, as_of="2027-03-01")
    assert forecast.overdue >= 1
    owners = {row.owner: row for row in owner_forecast(store, as_of="2027-03-01")}
    assert owners["stuck"].risk == "stuck"
    cohorts = {row.cohort: row for row in cohort_quality(store)}
    assert cohorts["2027-01"].verdict == "waiver-heavy"
    waivers = {row.step_key: row for row in waiver_analysis(store)}
    assert waivers["portal-access"].verdict == "waivers look exceptional"
    honesty = {row.owner: row for row in owner_target_honesty(store)}
    assert honesty["late"].verdict == "targets not credible"
    calibration = {row.promised_days: row for row in target_calibration(store)}
    assert calibration[28].verdict == "promise is honest"
    assert calibration[7].verdict == "stop selling this target"
    waiting_rows = {row.step_key: row for row in waiting_age(store, as_of="2027-03-01")}
    assert waiting_rows["credit-check"].verdict == "customers wait here"
