"""Onboarding analytics: funnel reach and cycle-time honesty."""

from helpers import ACTOR, make_customer
from truemark import onboarding
from truemark.onboarding_analytics import cycle_times, step_funnel
from truemark.store import Store

REQUIRED = ("intake-details", "credit-check", "contract-signed", "instrument-register")


def start_track(
    store: Store, code: str, *, owner: str = "sam", started: str = "2027-01-05"
) -> onboarding.Onboarding:
    customer = make_customer(store, code=f"CUST-{code}")
    return onboarding.start_onboarding(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        code=code,
        owner=owner,
        started_on=started,
        target_on="2027-02-01",
    )


def complete(store: Store, track_id: int, key: str, done_on: str = "2027-01-12") -> None:
    onboarding.complete_step(
        store, actor=ACTOR, onboarding_id=track_id, step_key=key, done_on=done_on, note="evidence"
    )


def activate(store: Store, track_id: int, finished_on: str) -> None:
    for key in REQUIRED:
        complete(store, track_id, key)
    onboarding.finish_onboarding(
        store, actor=ACTOR, onboarding_id=track_id, finished_on=finished_on, note="ready"
    )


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
    for key in REQUIRED:
        complete(store, track.id, key)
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
