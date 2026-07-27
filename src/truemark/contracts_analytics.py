"""Contract analytics: renewal pipeline and concentration.

The register lists contracts; analytics asks what the book
is worth and when it walks away. Renewal pipeline dates
the value expiring inside a window, concentration shows
how much annual value one customer carries, and due load
turns item intervals into the visit months the bench must
staff before the generate run discovers them.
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
