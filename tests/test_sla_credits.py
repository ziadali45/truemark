"""Contract SLA terms, credit assessment and settlement."""

import pytest

from helpers import (
    ACTOR,
    complete_job,
    make_contract,
    make_customer,
    make_instrument,
    make_standard,
    make_technician,
)
from truemark.errors import InvalidTransitionError
from truemark.jobs import create_job
from truemark.sla_assess import assess_credit, credit_balance, settle_credit
from truemark.sla_credits import SlaCredit, get_terms, list_credits, set_terms
from truemark.store import Store


def contract_with_late_job(store: Store) -> int:
    customer = make_customer(store)
    instrument = make_instrument(store, customer.id)
    contract = make_contract(store, customer.id)
    job = create_job(
        store,
        actor=ACTOR,
        code="JOB-LATE",
        instrument_id=instrument.id,
        received_on="2026-12-01",
        technician_id=make_technician(store).id,
        standard_id=make_standard(store).id,
        promised_on="2026-12-05",
    )
    complete_job(store, job.id)
    return contract.id


def assessed(store: Store, *, per_day: str, cap: str, grace: int = 0) -> SlaCredit:
    contract_id = contract_with_late_job(store)
    set_terms(
        store,
        actor=ACTOR,
        contract_id=contract_id,
        turnaround_days=5,
        credit_pct_per_late_day=per_day,
        cap_pct=cap,
        grace_days=grace,
        agreed_on="2026-01-02",
    )
    return assess_credit(
        store,
        actor=ACTOR,
        code="CR-1",
        contract_id=contract_id,
        period_start="2026-12-01",
        period_end="2026-12-31",
        period_value_cents=100000,
        assessed_on="2027-01-05",
    )


def test_credit_assessment_with_grace(store: Store) -> None:
    credit = assessed(store, per_day="2", cap="10", grace=1)
    assert get_terms(store, credit.contract_id).grace_days == 1
    # 5 days late less 1 grace = 4 late days at 2% = 8% of 100000.
    assert (credit.jobs_considered, credit.late_jobs, credit.late_days) == (1, 1, 4)
    assert credit.credit_cents == 8000
    assert [item.code for item in list_credits(store, contract_id=credit.contract_id)] == ["CR-1"]


def test_credit_settlement_order(store: Store) -> None:
    credit = assessed(store, per_day="1", cap="5")
    with pytest.raises(InvalidTransitionError, match="not issued"):
        settle_credit(store, actor=ACTOR, credit_id=credit.id, status="applied")
    settle_credit(store, actor=ACTOR, credit_id=credit.id, status="issued")
    assert credit_balance(store, credit.contract_id).outstanding_cents == credit.credit_cents
    settle_credit(store, actor=ACTOR, credit_id=credit.id, status="applied")
    balance = credit_balance(store, credit.contract_id)
    assert balance.applied_cents == credit.credit_cents
    assert balance.outstanding_cents == 0
