"""Assessing and settling SLA credits for a contract period."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from truemark import records
from truemark.contracts import get_contract
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.money import require_cents
from truemark.sla_credits import SlaCredit, get_credit, get_terms
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_code


def assess_credit(
    store: Store,
    *,
    actor: str,
    code: str,
    contract_id: int,
    period_start: str,
    period_end: str,
    period_value_cents: int,
    assessed_on: str,
    note: str | None = None,
) -> SlaCredit:
    """Freeze the credit earned by late jobs in one period."""
    cleaned = require_code("code", code)
    start = parse_date("period_start", period_start)
    end = parse_date("period_end", period_end)
    if end < start:
        raise ValidationError(f"period_end {end} is before period_start {start}")
    value = require_cents("period_value", period_value_cents)
    day = parse_date("assessed_on", assessed_on)
    with store.mutation(actor) as actor:
        contract = get_contract(store, contract_id)
        terms = get_terms(store, contract_id)
        rows = store.query_all(
            "SELECT j.promised_on, j.completed_on FROM calibration_jobs j"
            " JOIN instruments i ON i.id = j.instrument_id"
            " WHERE i.customer_id = ? AND j.status = 'completed'"
            " AND j.promised_on IS NOT NULL AND j.completed_on BETWEEN ? AND ?",
            (contract.customer_id, start.isoformat(), end.isoformat()),
        )
        late_jobs = 0
        late_days = 0
        for row in rows:
            promised = date.fromisoformat(str(row["promised_on"]))
            completed = date.fromisoformat(str(row["completed_on"]))
            overdue = (completed - promised).days - terms.grace_days
            if overdue > 0:
                late_jobs += 1
                late_days += overdue
        pct = min(terms.cap_pct, terms.credit_pct_per_late_day * late_days)
        credit = int(
            (Decimal(value) * pct / Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        )
        records.ensure_unique_code(store, "sla_credits", cleaned, "credit")
        credit_id = records.insert_fields(
            store,
            "sla_credits",
            {
                "code": cleaned,
                "contract_id": contract_id,
                "period_start": start.isoformat(),
                "period_end": end.isoformat(),
                "jobs_considered": len(rows),
                "late_jobs": late_jobs,
                "late_days": late_days,
                "period_value_cents": value,
                "credit_cents": credit,
                "assessed_on": day.isoformat(),
                "assessed_by": actor,
                "note": optional_text("note", note),
            },
        )
        records.audit_created(
            store, actor=actor, entity_type="sla_credit", entity_id=credit_id, code=cleaned
        )
    return get_credit(store, credit_id)


_TRANSITIONS = {
    "issued": "assessed",
    "applied": "issued",
    "waived": "assessed",
}


def settle_credit(store: Store, *, actor: str, credit_id: int, status: str) -> SlaCredit:
    """Issue, apply or waive an assessed credit, in that order."""
    require_choice("status", status, tuple(_TRANSITIONS))
    with store.mutation(actor) as actor:
        credit = get_credit(store, credit_id)
        records.require_status("credit", credit.code, credit.status, _TRANSITIONS[status])
        records.update_fields(store, "sla_credits", credit_id, {"status": status})
        records.audit_change(
            store, actor, f"sla_credit.{status}", "sla_credit", credit_id, credit.code
        )
    return get_credit(store, credit_id)


class CreditBalance(NamedTuple):
    contract_id: int
    assessed_cents: int
    issued_cents: int
    applied_cents: int
    waived_cents: int
    outstanding_cents: int


def credit_balance(store: Store, contract_id: int) -> CreditBalance:
    get_contract(store, contract_id)
    rows = store.query_all(
        "SELECT status, COALESCE(SUM(credit_cents), 0) AS total FROM sla_credits"
        " WHERE contract_id = ? GROUP BY status",
        (contract_id,),
    )
    totals = {str(row["status"]): int(row["total"]) for row in rows}
    return CreditBalance(
        contract_id=contract_id,
        assessed_cents=totals.get("assessed", 0),
        issued_cents=totals.get("issued", 0),
        applied_cents=totals.get("applied", 0),
        waived_cents=totals.get("waived", 0),
        outstanding_cents=totals.get("assessed", 0) + totals.get("issued", 0),
    )
