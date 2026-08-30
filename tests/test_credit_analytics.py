"""Credit analytics: duration, repeats, placers, ageing, releases."""

import pytest

from helpers import ACTOR, make_customer
from truemark.credit_analytics import (
    active_hold_ageing,
    hold_duration,
    placer_load,
    release_profile,
    repeat_holds,
)
from truemark.credit_holds import place_hold, release_hold
from truemark.errors import ValidationError
from truemark.store import Store


def test_duration_repeats_and_ageing(store: Store) -> None:
    customer = make_customer(store)
    first = place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="invoice unpaid",
        placed_on="2026-01-01",
    )
    release_hold(store, actor=ACTOR, hold_id=first.id, reason="paid", released_on="2026-02-01")
    place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="unpaid again",
        placed_on="2026-03-01",
    )
    duration = {row.source: row for row in hold_duration(store, as_of="2026-12-01")}
    assert duration["manual"].holds == 2
    assert duration["manual"].active == 1
    assert duration["level4"].verdict == "never used"
    repeats = repeat_holds(store, as_of="2026-12-01")
    assert repeats[0].holds == 2
    assert repeats[0].active_now is True
    assert repeats[0].verdict == "repeat and currently held"
    with pytest.raises(ValidationError):
        repeat_holds(store, as_of="2026-12-01", minimum=1)
    ageing = active_hold_ageing(store, as_of="2026-12-01")
    assert ageing[0].age_days == 275
    assert ageing[0].verdict == "release conversation overdue"


def test_placer_and_release_profiles(store: Store) -> None:
    customer = make_customer(store)
    hold = place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="overdue balance",
        placed_on="2026-01-01",
    )
    release_hold(store, actor=ACTOR, hold_id=hold.id, reason="paid", released_on="2026-01-05")
    placers = placer_load(store, as_of="2026-06-01")
    assert placers[0].holds_placed == 1
    assert placers[0].still_active == 0
    releases = release_profile(store)
    assert releases[0].releases == 1
    assert releases[0].quick_releases == 1
    assert releases[0].median_days_held == 4.0


def test_hold_ageing_and_release_branches(store: Store) -> None:
    customer = make_customer(store)
    place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="old debt",
        placed_on="2025-01-01",
    )
    duration = {row.source: row for row in hold_duration(store, as_of="2026-06-01")}
    assert duration["manual"].verdict == "manual holds forgotten"
    ageing = active_hold_ageing(store, as_of="2026-06-01")
    assert ageing[0].verdict == "held over a year"
    placers = placer_load(store, as_of="2026-06-01")
    assert placers[0].verdict == "long holds under this placer"
    other = make_customer(store, code="BETA")
    quick = place_hold(
        store,
        actor=ACTOR,
        customer_id=other.id,
        reason="brief",
        placed_on="2026-05-01",
    )
    release_hold(store, actor=ACTOR, hold_id=quick.id, reason="paid", released_on="2026-05-03")
    third = make_customer(store, code="GAMMA")
    quick_two = place_hold(
        store,
        actor=ACTOR,
        customer_id=third.id,
        reason="brief again",
        placed_on="2026-05-10",
    )
    release_hold(store, actor=ACTOR, hold_id=quick_two.id, reason="paid", released_on="2026-05-12")
    releases = release_profile(store)
    assert releases[0].verdict == "holds released within days"


def test_cycling_customer_and_ageing_hold(store: Store) -> None:
    customer = make_customer(store)
    for index, placed in enumerate(("2025-01-01", "2025-06-01")):
        hold = place_hold(
            store,
            actor=ACTOR,
            customer_id=customer.id,
            reason=f"debt {index}",
            placed_on=placed,
        )
        release_hold(
            store,
            actor=ACTOR,
            hold_id=hold.id,
            reason="paid",
            released_on="2025-07-01" if index else "2025-02-01",
        )
    place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="again",
        placed_on="2026-01-01",
    )
    repeats = repeat_holds(store, as_of="2026-06-01")
    assert repeats[0].verdict == "cycling and currently held"
    ageing = active_hold_ageing(store, as_of="2026-06-01")
    assert ageing[0].verdict == "ageing hold"


def test_recent_hold_and_quarter_releases(store: Store) -> None:
    customer = make_customer(store)
    place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="new",
        placed_on="2026-05-20",
    )
    ageing = active_hold_ageing(store, as_of="2026-06-01")
    assert ageing[0].verdict == "recent hold"
    other = make_customer(store, code="BETA")
    hold = place_hold(
        store,
        actor=ACTOR,
        customer_id=other.id,
        reason="slow",
        placed_on="2025-01-01",
    )
    release_hold(store, actor=ACTOR, hold_id=hold.id, reason="settled", released_on="2025-12-01")
    releases = release_profile(store)
    assert releases[0].verdict == "releases only after quarters"
    duration = {row.source: row for row in hold_duration(store, as_of="2026-06-01")}
    assert duration["manual"].verdict == "manual holds forgotten"


def test_none_released_and_repeat_held(store: Store) -> None:
    customer = make_customer(store)
    first = place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="one",
        placed_on="2026-01-01",
    )
    other = make_customer(store, code="BETA")
    place_hold(
        store,
        actor=ACTOR,
        customer_id=other.id,
        reason="two",
        placed_on="2026-02-01",
    )
    duration = {row.source: row for row in hold_duration(store, as_of="2026-03-01")}
    assert duration["manual"].verdict == "none ever released"
    release_hold(store, actor=ACTOR, hold_id=first.id, reason="paid", released_on="2026-02-15")
    place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="again",
        placed_on="2026-02-20",
    )
    repeats = repeat_holds(store, as_of="2026-03-01")
    assert repeats[0].verdict == "repeat and currently held"
    placers = placer_load(store, as_of="2026-03-01")
    assert placers[0].verdict == "ordinary load"


def test_holds_drag_and_most_of_year(store: Store) -> None:
    customer = make_customer(store)
    hold = place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="slow",
        placed_on="2025-01-01",
    )
    release_hold(
        store,
        actor=ACTOR,
        hold_id=hold.id,
        reason="settled",
        released_on="2025-06-01",
    )
    second = place_hold(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        reason="again",
        placed_on="2025-07-01",
    )
    release_hold(
        store,
        actor=ACTOR,
        hold_id=second.id,
        reason="settled",
        released_on="2025-12-01",
    )
    duration = {row.source: row for row in hold_duration(store, as_of="2026-01-01")}
    assert duration["manual"].verdict == "holds drag for quarters"
    repeats = repeat_holds(store, as_of="2026-01-01")
    assert repeats[0].verdict in ("held most of a year in total", "repeat customer")
