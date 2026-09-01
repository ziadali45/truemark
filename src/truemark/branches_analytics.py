"""Branch analytics: transfer routes, flow balance and condition.

Consolidation counts what each branch holds; analytics
reads the movement between them. Route pace shows which
lanes run late against their own expected dates, flow
balance names branches that only ever send or only ever
receive, and receipt condition turns damage in transit
from anecdote into a rate per lane.

Dispatcher load ages open shipments from dispatch, so the
person who sent a standard owns chasing it rather than
the receiving branch discovering the gap at calibration
time. Cancelled transfers stay in the entity mix because
a lane that keeps recalling reference standards is moving
the laboratory's traceability base around.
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


class ConditionProfile(NamedTuple):
    condition: str
    receipts: int
    share_pct: float | None
    lanes: str
    verdict: str


def condition_profile(store: Store) -> list[ConditionProfile]:
    """Receipt condition across completed transfers.

    Damage recorded at receipt is the only honest measure
    of packing and courier quality. Lanes are listed for
    non-good conditions so the conversation starts with
    the route, not the network.
    """
    codes = _codes(store)
    received = [t for t in _transfers(store) if t.status == "received"]
    grouped: dict[str, list[BranchTransfer]] = {}
    for transfer in received:
        grouped.setdefault(transfer.condition_on_receipt or "(unrecorded)", []).append(transfer)
    rows: list[ConditionProfile] = []
    for condition, transfers in grouped.items():
        lanes = sorted(
            {
                f"{codes.get(t.from_branch_id, '?')}->{codes.get(t.to_branch_id, '?')}"
                for t in transfers
            }
        )
        share = round(100.0 * len(transfers) / len(received), 1) if received else None
        if condition == "(unrecorded)":
            verdict = "condition not recorded"
        elif condition != "good" and share is not None and share >= 20:
            verdict = "damage is routine"
        elif condition != "good":
            verdict = "damage to investigate"
        else:
            verdict = "arriving intact"
        rows.append(
            ConditionProfile(
                condition=condition,
                receipts=len(transfers),
                share_pct=share,
                lanes=", ".join(lanes),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.receipts, row.condition))


class EntityMix(NamedTuple):
    entity_kind: str
    transfers: int
    received: int
    cancelled: int
    median_transit_days: float | None
    verdict: str


def entity_mix(store: Store) -> list[EntityMix]:
    """Transfers by what moved: standards against instruments.

    Standards moving constantly means the reference base is
    never where the work is; instruments moving means
    customer kit travelling between benches. Cancellation
    rate beside volume shows which kind gets recalled.
    """
    grouped: dict[str, list[BranchTransfer]] = {}
    for transfer in _transfers(store):
        grouped.setdefault(transfer.entity_kind, []).append(transfer)
    rows: list[EntityMix] = []
    for kind, transfers in sorted(grouped.items()):
        received = [t for t in transfers if t.received_on is not None]
        transit = [
            (t.received_on - t.dispatched_on).days for t in received if t.received_on is not None
        ]
        cancelled = sum(1 for t in transfers if t.status == "cancelled")
        if transfers and cancelled * 3 >= len(transfers):
            verdict = "often recalled"
        elif kind == "standard" and len(transfers) >= 10:
            verdict = "reference base keeps moving"
        elif transit and median(transit) >= 14:
            verdict = "slow to land"
        else:
            verdict = "ordinary movement"
        rows.append(
            EntityMix(
                entity_kind=kind,
                transfers=len(transfers),
                received=len(received),
                cancelled=cancelled,
                median_transit_days=float(median(transit)) if transit else None,
                verdict=verdict,
            )
        )
    return rows


class DispatcherLoad(NamedTuple):
    dispatched_by: str
    dispatched: int
    received: int
    still_in_transit: int
    oldest_in_transit_days: int | None
    verdict: str


def dispatcher_load(store: Store, *, as_of: str) -> list[DispatcherLoad]:
    """Transfers per dispatcher, with what is still missing.

    The person who dispatched a shipment owns chasing it.
    Oldest still-in-transit age per dispatcher turns a
    network delay into a named follow-up list.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[str, list[BranchTransfer]] = {}
    for transfer in _transfers(store):
        grouped.setdefault(transfer.dispatched_by, []).append(transfer)
    rows: list[DispatcherLoad] = []
    for dispatcher, transfers in grouped.items():
        open_rows = [t for t in transfers if t.status == "in_transit"]
        oldest = max(((day - t.dispatched_on).days for t in open_rows), default=None)
        if oldest is not None and oldest > 30:
            verdict = "shipments missing a month"
        elif len(open_rows) >= 3:
            verdict = "several shipments open"
        elif open_rows:
            verdict = "chasing normally"
        else:
            verdict = "all landed"
        rows.append(
            DispatcherLoad(
                dispatched_by=dispatcher,
                dispatched=len(transfers),
                received=sum(1 for t in transfers if t.status == "received"),
                still_in_transit=len(open_rows),
                oldest_in_transit_days=oldest,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-(row.oldest_in_transit_days or 0), row.dispatched_by))
