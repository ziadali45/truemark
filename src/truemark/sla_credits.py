"""Customer contract SLA credits.

Terms state the turnaround promise and the credit earned per
late day, capped as a percentage of the period value. Assessing
a period counts the contract customer's completed jobs against
their promised dates (less grace days) and freezes the credit;
issuing and applying are separate named decisions, so a credit
is never silently netted against an invoice.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.contracts import get_contract
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.store import Store
from truemark.validation import decimal_text, parse_positive_decimal, require_positive_int

STATUSES = ("assessed", "issued", "applied", "waived")


class SlaTerms(NamedTuple):
    id: int
    contract_id: int
    turnaround_days: int
    credit_pct_per_late_day: Decimal
    cap_pct: Decimal
    grace_days: int
    agreed_on: date
    agreed_by: str


class SlaCredit(NamedTuple):
    id: int
    code: str
    contract_id: int
    period_start: date
    period_end: date
    jobs_considered: int
    late_jobs: int
    late_days: int
    period_value_cents: int
    credit_cents: int
    status: str
    assessed_on: date
    assessed_by: str
    note: str


_TERMS_COLUMNS = (
    "id, contract_id, turnaround_days, credit_pct_per_late_day, cap_pct, "
    "grace_days, agreed_on, agreed_by"
)
CREDIT_COLUMNS = (
    "id, code, contract_id, period_start, period_end, jobs_considered, late_jobs, "
    "late_days, period_value_cents, credit_cents, status, assessed_on, assessed_by, note"
)


def set_terms(
    store: Store,
    *,
    actor: str,
    contract_id: int,
    turnaround_days: int,
    credit_pct_per_late_day: str,
    cap_pct: str,
    agreed_on: str,
    grace_days: int = 0,
) -> SlaTerms:
    per_day = parse_positive_decimal("credit_pct_per_late_day", credit_pct_per_late_day)
    cap = parse_positive_decimal("cap_pct", cap_pct)
    if cap > 100:
        raise ValidationError("cap_pct must not exceed 100")
    day = parse_date("agreed_on", agreed_on)
    with store.mutation(actor) as actor:
        contract = get_contract(store, contract_id)
        existing = store.query_one("SELECT id FROM sla_terms WHERE contract_id = ?", (contract_id,))
        fields = {
            "contract_id": contract_id,
            "turnaround_days": require_positive_int(
                "turnaround_days", turnaround_days, maximum=365
            ),
            "credit_pct_per_late_day": decimal_text(per_day),
            "cap_pct": decimal_text(cap),
            "grace_days": grace_days,
            "agreed_on": day.isoformat(),
            "agreed_by": actor,
        }
        if grace_days < 0 or grace_days > 30:
            raise ValidationError("grace_days must be between 0 and 30")
        if existing is None:
            terms_id = records.insert_fields(store, "sla_terms", fields)
        else:
            terms_id = int(existing["id"])
            records.update_fields(store, "sla_terms", terms_id, fields)
        records.audit_change(
            store, actor, "contract.sla_terms", "contract", contract_id, contract.code
        )
    return get_terms(store, contract_id)


def get_terms(store: Store, contract_id: int) -> SlaTerms:
    row = records.require_row(
        store,
        f"SELECT {_TERMS_COLUMNS} FROM sla_terms WHERE contract_id = ?",
        (contract_id,),
        f"no SLA terms for contract {contract_id}",
    )
    return records.from_row(SlaTerms, row)


def get_credit(store: Store, credit_id: int) -> SlaCredit:
    return records.get_record(store, SlaCredit, "sla_credits", CREDIT_COLUMNS, credit_id, "credit")


def list_credits(
    store: Store,
    *,
    contract_id: int | None = None,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[SlaCredit]:
    records.validate_status("credit", status, STATUSES)
    return records.list_filtered(
        store,
        SlaCredit,
        "sla_credits",
        CREDIT_COLUMNS,
        [("contract_id", contract_id), ("status", status)],
        "period_start, code",
        page=(limit, offset),
    )
