"""Branch analytics: transfer routes, flow balance and condition.

Consolidation counts what each branch holds; analytics
reads the movement between them. Route pace shows which
lanes run late against their own expected dates, flow
balance names branches that only ever send or only ever
receive, and receipt condition turns damage in transit
from anecdote into a rate per lane.
"""

from statistics import median
from typing import NamedTuple

from truemark.branches import list_branches
from truemark.branches_transfers import BranchTransfer, list_transfers
from truemark.dates import parse_date
from truemark.store import Store


def _codes(store: Store) -> dict[int, str]:
    return {branch.id: branch.code for branch in list_branches(store, limit=None)}


def _transfers(store: Store) -> list[BranchTransfer]:
    return list_transfers(store, limit=None)


class RoutePace(NamedTuple):
    from_branch: str
    to_branch: str
    transfers: int
    received: int
    median_transit_days: float | None
    late_pct: float | None
    verdict: str


def route_pace(store: Store) -> list[RoutePace]:
    """Transit time and lateness per branch-to-branch lane.

    Expected dates are set at dispatch, so lateness is
    judged against the promise made for that shipment,
    not a network average. A lane late half the time has
    a courier or a packing problem with an address.
    """
    codes = _codes(store)
    grouped: dict[tuple[int, int], list[BranchTransfer]] = {}
    for transfer in _transfers(store):
        if transfer.status == "cancelled":
            continue
        grouped.setdefault((transfer.from_branch_id, transfer.to_branch_id), []).append(transfer)
    rows: list[RoutePace] = []
    for (origin, destination), transfers in grouped.items():
        received = [t for t in transfers if t.received_on is not None]
        transit = [
            (t.received_on - t.dispatched_on).days for t in received if t.received_on is not None
        ]
        dated = [t for t in received if t.expected_on is not None]
        late = sum(
            1
            for t in dated
            if t.received_on is not None
            and t.expected_on is not None
            and t.received_on > t.expected_on
        )
        late_pct = round(100.0 * late / len(dated), 1) if dated else None
        if late_pct is not None and late_pct >= 50:
            verdict = "lane routinely late"
        elif transit and median(transit) >= 14:
            verdict = "slow lane"
        elif not received:
            verdict = "nothing received yet"
        else:
            verdict = "lane performing"
        rows.append(
            RoutePace(
                from_branch=codes.get(origin, str(origin)),
                to_branch=codes.get(destination, str(destination)),
                transfers=len(transfers),
                received=len(received),
                median_transit_days=float(median(transit)) if transit else None,
                late_pct=late_pct,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-(row.late_pct or 0), row.from_branch, row.to_branch))


class BranchFlow(NamedTuple):
    branch_code: str
    sent: int
    received: int
    in_transit_in: int
    in_transit_out: int
    net_received: int
    verdict: str


def branch_flow(store: Store, *, as_of: str) -> list[BranchFlow]:
    """Sent against received transfers per branch.

    A branch that only sends is being hollowed out; one
    that only receives is accumulating standards it may
    not need. In-transit counts sit beside completed flow
    so a branch mid-shipment is not judged early.
    """
    parse_date("as_of", as_of)
    codes = _codes(store)
    transfers = _transfers(store)
    rows: list[BranchFlow] = []
    for branch_id, code in sorted(codes.items(), key=lambda item: item[1]):
        sent = [t for t in transfers if t.from_branch_id == branch_id and t.status == "received"]
        received = [t for t in transfers if t.to_branch_id == branch_id and t.status == "received"]
        transit_in = sum(
            1 for t in transfers if t.to_branch_id == branch_id and t.status == "in_transit"
        )
        transit_out = sum(
            1 for t in transfers if t.from_branch_id == branch_id and t.status == "in_transit"
        )
        net = len(received) - len(sent)
        if sent and not received:
            verdict = "only ever sends"
        elif received and not sent:
            verdict = "only ever receives"
        elif transit_in >= 3:
            verdict = "inbound queue building"
        elif not sent and not received:
            verdict = "no transfer traffic"
        else:
            verdict = "balanced flow"
        rows.append(
            BranchFlow(
                branch_code=code,
                sent=len(sent),
                received=len(received),
                in_transit_in=transit_in,
                in_transit_out=transit_out,
                net_received=net,
                verdict=verdict,
            )
        )
    return rows
