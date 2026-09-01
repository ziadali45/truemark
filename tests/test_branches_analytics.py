"""Branch analytics: routes, flow, condition, dispatchers."""

from helpers import ACTOR, make_standard
from truemark.branches import create_branch
from truemark.branches_analytics import (
    branch_flow,
    condition_profile,
    dispatcher_load,
    entity_mix,
    route_pace,
)
from truemark.branches_transfers import dispatch_transfer, receive_transfer
from truemark.store import Store


def two_branches(store: Store) -> tuple[int, int]:
    cairo = create_branch(store, actor=ACTOR, code="CAI", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX", name="Alexandria")
    return cairo.id, alex.id


def test_route_pace_flow_and_condition(store: Store) -> None:
    cairo, alex = two_branches(store)
    standard = make_standard(store)
    transfer = dispatch_transfer(
        store,
        actor=ACTOR,
        code="TR-1",
        from_branch_id=cairo,
        to_branch_id=alex,
        dispatched_on="2026-06-01",
        standard_id=standard.id,
        expected_on="2026-06-03",
    )
    receive_transfer(
        store, actor=ACTOR, transfer_id=transfer.id, received_on="2026-06-08", condition="damaged"
    )
    pace = route_pace(store)
    assert pace[0].from_branch == "CAI"
    assert pace[0].median_transit_days == 7.0
    assert pace[0].late_pct == 100.0
    assert pace[0].verdict == "lane routinely late"
    flow = {row.branch_code: row for row in branch_flow(store, as_of="2026-06-10")}
    assert flow["CAI"].verdict == "only ever sends"
    assert flow["ALX"].net_received == 1
    condition = condition_profile(store)
    assert condition[0].condition == "damaged"
    assert condition[0].verdict == "damage is routine"
    assert condition[0].lanes == "CAI->ALX"


def test_entity_mix_and_dispatcher_load(store: Store) -> None:
    cairo, alex = two_branches(store)
    standard = make_standard(store)
    dispatch_transfer(
        store,
        actor=ACTOR,
        code="TR-9",
        from_branch_id=cairo,
        to_branch_id=alex,
        dispatched_on="2026-05-01",
        standard_id=standard.id,
    )
    mix = entity_mix(store)
    assert mix[0].entity_kind == "standard"
    assert mix[0].transfers == 1
    load = dispatcher_load(store, as_of="2026-06-15")
    assert load[0].still_in_transit == 1
    assert load[0].oldest_in_transit_days == 45
    assert load[0].verdict == "shipments missing a month"


def test_route_and_flow_verdict_branches(store: Store) -> None:
    cairo, alex = two_branches(store)
    create_branch(store, actor=ACTOR, code="GIZ", name="Giza")
    standard = make_standard(store)
    slow = dispatch_transfer(
        store,
        actor=ACTOR,
        code="TR-SLOW",
        from_branch_id=cairo,
        to_branch_id=alex,
        dispatched_on="2026-06-01",
        standard_id=standard.id,
    )
    receive_transfer(store, actor=ACTOR, transfer_id=slow.id, received_on="2026-06-20")
    pace = route_pace(store)
    assert pace[0].verdict == "slow lane"
    flow = {row.branch_code: row for row in branch_flow(store, as_of="2026-06-21")}
    assert flow["ALX"].verdict == "only ever receives"
    assert flow["GIZ"].verdict == "no transfer traffic"
    condition = condition_profile(store)
    assert condition[0].condition == "good"
    assert condition[0].verdict == "arriving intact"
    mix = entity_mix(store)
    assert mix[0].verdict == "slow to land"
    load = dispatcher_load(store, as_of="2026-06-21")
    assert load[0].verdict == "all landed"


def test_open_shipment_verdicts(store: Store) -> None:
    cairo, alex = two_branches(store)
    for index in range(3):
        standard = make_standard(store, code=f"STD-OPEN-{index}")
        dispatch_transfer(
            store,
            actor=ACTOR,
            code=f"TR-OPEN-{index}",
            from_branch_id=cairo,
            to_branch_id=alex,
            dispatched_on="2026-06-01",
            standard_id=standard.id,
        )
    pace = route_pace(store)
    assert pace[0].verdict == "nothing received yet"
    flow = {row.branch_code: row for row in branch_flow(store, as_of="2026-06-10")}
    assert flow["ALX"].verdict == "inbound queue building"
    load = dispatcher_load(store, as_of="2026-06-10")
    assert load[0].verdict == "several shipments open"
    load = dispatcher_load(store, as_of="2026-08-01")
    assert load[0].verdict == "shipments missing a month"


def test_balanced_flow_and_chasing(store: Store) -> None:
    cairo, alex = two_branches(store)
    first = make_standard(store, code="STD-B1")
    out = dispatch_transfer(
        store,
        actor=ACTOR,
        code="TR-B1",
        from_branch_id=cairo,
        to_branch_id=alex,
        dispatched_on="2026-06-01",
        standard_id=first.id,
        expected_on="2026-06-05",
    )
    receive_transfer(store, actor=ACTOR, transfer_id=out.id, received_on="2026-06-03")
    second = make_standard(store, code="STD-B2")
    back = dispatch_transfer(
        store,
        actor=ACTOR,
        code="TR-B2",
        from_branch_id=alex,
        to_branch_id=cairo,
        dispatched_on="2026-06-04",
        standard_id=second.id,
    )
    receive_transfer(
        store,
        actor=ACTOR,
        transfer_id=back.id,
        received_on="2026-06-06",
        condition="worn",
    )
    flow = {row.branch_code: row for row in branch_flow(store, as_of="2026-06-10")}
    assert flow["CAI"].verdict == "balanced flow"
    pace = route_pace(store)
    assert pace[0].verdict == "lane performing"
    third = make_standard(store, code="STD-B3")
    dispatch_transfer(
        store,
        actor=ACTOR,
        code="TR-B3",
        from_branch_id=cairo,
        to_branch_id=alex,
        dispatched_on="2026-06-08",
        standard_id=third.id,
    )
    load = dispatcher_load(store, as_of="2026-06-10")
    assert load[0].verdict == "chasing normally"
    condition = {row.condition: row for row in condition_profile(store)}
    assert condition["worn"].verdict == "damage is routine"


def test_often_recalled_entity(store: Store) -> None:
    from truemark.branches_transfers import cancel_transfer

    cairo, alex = two_branches(store)
    for index in range(3):
        standard = make_standard(store, code=f"STD-C{index}")
        transfer = dispatch_transfer(
            store,
            actor=ACTOR,
            code=f"TR-C{index}",
            from_branch_id=cairo,
            to_branch_id=alex,
            dispatched_on="2026-06-01",
            standard_id=standard.id,
        )
        cancel_transfer(store, actor=ACTOR, transfer_id=transfer.id)
    mix = entity_mix(store)
    assert mix[0].verdict == "often recalled"
    flow = {row.branch_code: row for row in branch_flow(store, as_of="2026-06-10")}
    assert flow["CAI"].verdict == "no transfer traffic"
