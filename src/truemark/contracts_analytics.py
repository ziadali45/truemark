"""Contract analytics: renewal pipeline and concentration.

The register lists contracts; analytics asks what the book
is worth and when it walks away. Renewal pipeline dates
the value expiring inside a window, concentration shows
how much annual value one customer carries, and due load
turns item intervals into the visit months the bench must
staff before the generate run discovers them.

Concentration is measured on annualised item value, not
contract count, because one large customer with three
instruments matters more than five small ones. Dormancy
distinguishes contracts never visited from visits merely
slipping, since the first is a sales promise the laboratory
has not started keeping and the second is scheduling debt.
"""

from fractions import Fraction
from typing import NamedTuple

from truemark.contracts import ContractItem, ContractStatus, ServiceContract, list_contracts
from truemark.contracts_items import list_items
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store


def _annual_cents(items: list[ContractItem]) -> int:
    total = sum(Fraction(item.price_cents * 12, item.interval_months) for item in items)
    return int(total + Fraction(1, 2))


def _book(store: Store) -> list[tuple[ServiceContract, list[ContractItem]]]:
    return [(contract, list_items(store, contract.id)) for contract in list_contracts(store)]


class RenewalRow(NamedTuple):
    code: str
    customer_id: int
    status: str
    ends_on: str
    days_left: int
    items: int
    annual_value_cents: int
    verdict: str


def renewal_pipeline(store: Store, *, as_of: str, within_days: int = 180) -> list[RenewalRow]:
    """Live contracts ending inside the window, value attached.

    A contract ending in ninety days with no renewal talk
    started is revenue already half lost; the verdict
    separates those from contracts merely approaching a
    routine anniversary. Suspended contracts are included:
    they expire just as finally as active ones.
    """
    if within_days < 30 or within_days > 1095:
        raise ValidationError("within_days must be between 30 and 1095")
    day = parse_date("as_of", as_of)
    rows: list[RenewalRow] = []
    for contract, items in _book(store):
        if contract.status not in (ContractStatus.ACTIVE, ContractStatus.SUSPENDED):
            continue
        days_left = (contract.ends_on - day).days
        if days_left > within_days:
            continue
        if days_left < 0:
            verdict = "past end, still live"
        elif contract.status is ContractStatus.SUSPENDED:
            verdict = "suspended and expiring"
        elif days_left <= 90:
            verdict = "renewal talk overdue"
        else:
            verdict = "plan the renewal"
        rows.append(
            RenewalRow(
                code=contract.code,
                customer_id=contract.customer_id,
                status=contract.status.value,
                ends_on=contract.ends_on.isoformat(),
                days_left=days_left,
                items=len(items),
                annual_value_cents=_annual_cents(items),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.days_left, row.code))


class CustomerConcentration(NamedTuple):
    customer_id: int
    live_contracts: int
    items: int
    annual_value_cents: int
    share_pct: float | None
    nearest_end: str | None
    verdict: str


def customer_concentration(store: Store) -> list[CustomerConcentration]:
    """Annual contract value per customer, share of the book.

    One customer carrying a third of contracted value is a
    negotiation the lab does not control. Only live
    contracts count; a cancelled book is history, however
    large it once was.
    """
    by_customer: dict[int, list[tuple[ServiceContract, list[ContractItem]]]] = {}
    for contract, items in _book(store):
        if contract.status not in (ContractStatus.ACTIVE, ContractStatus.SUSPENDED):
            continue
        by_customer.setdefault(contract.customer_id, []).append((contract, items))
    totals = {
        customer_id: sum(_annual_cents(items) for _contract, items in entries)
        for customer_id, entries in by_customer.items()
    }
    book_total = sum(totals.values())
    rows: list[CustomerConcentration] = []
    for customer_id, entries in by_customer.items():
        value = totals[customer_id]
        share = round(100.0 * value / book_total, 1) if book_total else None
        if share is not None and share >= 33:
            verdict = "a third of the book"
        elif share is not None and share >= 20:
            verdict = "material concentration"
        elif len(entries) >= 3:
            verdict = "broad but shallow"
        else:
            verdict = "ordinary share"
        rows.append(
            CustomerConcentration(
                customer_id=customer_id,
                live_contracts=len(entries),
                items=sum(len(items) for _contract, items in entries),
                annual_value_cents=value,
                share_pct=share,
                nearest_end=min(c.ends_on for c, _items in entries).isoformat(),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.annual_value_cents, row.customer_id))


class IntervalMix(NamedTuple):
    interval_months: int
    items: int
    annual_value_cents: int
    mean_price_cents: int
    verdict: str


def interval_mix(store: Store) -> list[IntervalMix]:
    """Covered items grouped by visit interval, drafts excluded."""
    grouped: dict[int, list[ContractItem]] = {}
    for contract, items in _book(store):
        if contract.status is ContractStatus.DRAFT:
            continue
        for item in items:
            grouped.setdefault(item.interval_months, []).append(item)
    rows: list[IntervalMix] = []
    total_items = sum(len(items) for items in grouped.values())
    for interval, items in sorted(grouped.items()):
        if interval <= 3 and len(items) * 2 > total_items:
            verdict = "bench load is mostly short-cycle"
        elif interval >= 24:
            verdict = "assurance stretched thin"
        elif interval == 12:
            verdict = "the standard year"
        else:
            verdict = "ordinary interval"
        rows.append(
            IntervalMix(
                interval_months=interval,
                items=len(items),
                annual_value_cents=_annual_cents(items),
                mean_price_cents=sum(i.price_cents for i in items) // len(items),
                verdict=verdict,
            )
        )
    return rows


class DueLoad(NamedTuple):
    month: str
    items_due: int
    contracts: int
    value_cents: int
    overdue_items: int
    verdict: str


def due_load(store: Store, *, as_of: str, months: int = 6) -> list[DueLoad]:
    """Contract items falling due month by month ahead."""
    if months < 1 or months > 24:
        raise ValidationError("months must be between 1 and 24")
    day = parse_date("as_of", as_of)
    live = [
        (contract, items)
        for contract, items in _book(store)
        if contract.status is ContractStatus.ACTIVE
    ]
    buckets: dict[tuple[int, int], list[tuple[int, ContractItem]]] = {}
    overdue: list[tuple[int, ContractItem]] = []
    for contract, items in live:
        for item in items:
            if item.next_due_on < day:
                overdue.append((contract.id, item))
            key = (item.next_due_on.year, item.next_due_on.month)
            buckets.setdefault(key, []).append((contract.id, item))
    start = (day.year, day.month)
    rows: list[DueLoad] = []
    year, month = start
    for _ in range(months):
        entries = list(buckets.get((year, month), []))
        late = 0
        if (year, month) == start:
            late = len(overdue)
            seen = {(cid, item.id) for cid, item in entries}
            entries.extend(e for e in overdue if (e[0], e[1].id) not in seen)
        if late:
            verdict = "carries overdue visits"
        elif len(entries) >= 10:
            verdict = "heavy visit month"
        elif entries:
            verdict = "routine load"
        else:
            verdict = "quiet month"
        rows.append(
            DueLoad(
                month=f"{year}-{month:02d}",
                items_due=len(entries),
                contracts=len({cid for cid, _item in entries}),
                value_cents=sum(item.price_cents for _cid, item in entries),
                overdue_items=late,
                verdict=verdict,
            )
        )
        month += 1
        if month > 12:
            month = 1
            year += 1
    return rows


class DormantContract(NamedTuple):
    code: str
    customer_id: int
    items: int
    never_generated: int
    overdue_items: int
    annual_value_cents: int
    verdict: str


def dormant_contracts(store: Store, *, as_of: str) -> list[DormantContract]:
    """Active contracts whose items never became jobs."""
    day = parse_date("as_of", as_of)
    rows: list[DormantContract] = []
    for contract, items in _book(store):
        if contract.status is not ContractStatus.ACTIVE or not items:
            continue
        never = sum(1 for item in items if item.last_job_id is None)
        overdue = sum(1 for item in items if item.next_due_on < day)
        if never == 0 and overdue == 0:
            continue
        if never == len(items) and overdue:
            verdict = "sold but never visited"
        elif overdue:
            verdict = "visits slipping"
        else:
            verdict = "not yet due"
        rows.append(
            DormantContract(
                code=contract.code,
                customer_id=contract.customer_id,
                items=len(items),
                never_generated=never,
                overdue_items=overdue,
                annual_value_cents=_annual_cents(items),
                verdict=verdict,
            )
        )
    rank = {"sold but never visited": 0, "visits slipping": 1}
    return sorted(rows, key=lambda row: (rank.get(row.verdict, 2), row.code))
