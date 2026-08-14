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
