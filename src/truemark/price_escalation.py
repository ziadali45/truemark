"""Price escalation clauses on service contracts.

A clause ties a contract to a named index movement, bounded by
its cap in either direction. Previewing computes new prices
without touching the list; applying rewrites a draft list in
one transaction and snapshots each moved price for audit.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark import records
from truemark.contracts import ContractStatus, get_contract
from truemark.dates import parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_decimal,
    require_code,
    require_text,
)

STATUSES = ("active", "retired")


class EscalationClause(NamedTuple):
    id: int
    code: str
    contract_id: int
    index_name: str
    percent: Decimal
    cap_percent: Decimal | None
    effective_on: date
    status: str
    created_by: str
    note: str


COLUMNS = (
    "id, code, contract_id, index_name, percent, cap_percent, "
    "effective_on, status, created_by, note"
)


def applied_percent(clause: EscalationClause) -> Decimal:
    """The percent that actually moves prices, cap applied both ways.

    A clause written for a rising index with a five percent cap
    moves prices five percent when the index jumps eight, and
    the same clause recorded for a falling index stops at minus
    five: the cap is a collar around the movement, not only a
    ceiling on increases, because the customer negotiated the
    worst case in both directions when the clause was signed.
    Preview and application share this one calculation, so the
    numbers a manager approves are the numbers that land.
    """
    if clause.cap_percent is None:
        return clause.percent
    return max(-clause.cap_percent, min(clause.cap_percent, clause.percent))


def escalated_cents(price_cents: int, percent: Decimal) -> int:
    """One price moved by a percent, rounded half-up to whole cents."""
    moved = Decimal(price_cents) * (Decimal(100) + percent) / Decimal(100)
    return int(moved.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _percent(field: str, value: str, *, cap: bool = False) -> Decimal:
    number = parse_decimal(field, value)
    if cap and not Decimal(0) < number <= Decimal(100):
        raise ValidationError(f"{field} must be above 0 and at most 100, got {value!r}")
    if not cap and not Decimal(-50) < number <= Decimal(100):
        raise ValidationError(f"{field} must be above -50 and at most 100, got {value!r}")
    if number == 0 and not cap:
        raise ValidationError(f"{field} must not be zero; a clause that moves nothing is noise")
    return number


def create_clause(
    store: Store,
    *,
    actor: str,
    code: str,
    contract_id: int,
    index_name: str,
    percent: str,
    effective_on: str,
    cap_percent: str | None = None,
    note: str | None = None,
) -> EscalationClause:
    """Record an index movement clause against a live contract.

    The effective date must fall inside the contract term: a
    clause effective after the contract ends could only ever
    move prices nobody agreed to, and one effective before it
    starts belongs to the previous contract, not this one.
    """
    cleaned = require_code("code", code)
    movement = _percent("percent", percent)
    cap = _percent("cap_percent", cap_percent, cap=True) if cap_percent else None
    effective = parse_date("effective_on", effective_on)
    with store.mutation(actor) as actor:
        contract = get_contract(store, contract_id)
        if contract.status in (ContractStatus.EXPIRED, ContractStatus.CANCELLED):
            raise BlockedError(
                f"contract {contract.code} is {contract.status.value}; no new clauses"
            )
        if not contract.starts_on <= effective <= contract.ends_on:
            raise ValidationError(
                f"effective_on {effective} is outside contract {contract.code} term"
            )
        clause_id = records.create_coded(
            store,
            actor,
            "escalation_clauses",
            "escalation clause",
            "escalation_clause",
            cleaned,
            {
                "contract_id": contract_id,
                "index_name": require_text("index_name", index_name),
                "percent": decimal_text(movement),
                "cap_percent": decimal_text(cap) if cap is not None else None,
                "effective_on": effective.isoformat(),
                "created_by": actor,
                "note": optional_text("note", note),
            },
        )
    return get_clause(store, clause_id)


def get_clause(store: Store, clause_id: int) -> EscalationClause:
    return records.get_record(
        store, EscalationClause, "escalation_clauses", COLUMNS, clause_id, "escalation clause"
    )


def list_clauses(
    store: Store, *, contract_id: int | None = None, status: str | None = None
) -> list[EscalationClause]:
    records.validate_status("escalation clause", status, STATUSES)
    if contract_id is not None:
        get_contract(store, contract_id)
    where, params = records.where_clause([("contract_id", contract_id), ("status", status)])
    sql = f"SELECT {COLUMNS} FROM escalation_clauses{where} ORDER BY effective_on, code"
    return records.list_records(store, EscalationClause, sql, params)
