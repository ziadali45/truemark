"""Supplier evaluation: weighted scores, evidence, approval gate."""

from datetime import date
from decimal import Decimal

import pytest

from helpers import ACTOR, make_job
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store
from truemark.subcontract import create_subcontractor, return_order, send_job
from truemark.supplier_approval import evaluations_due, get_approval, supplier_standing
from truemark.supplier_evaluate import evaluate_supplier
from truemark.supplier_evaluation import list_evaluations, outcome_for, overall_score


def evaluate(store: Store, sub_id: int, code: str = "EV-1", quality: int = 5):
    return evaluate_supplier(
        store,
        actor=ACTOR,
        code=code,
        subcontractor_id=sub_id,
        evaluated_on="2026-12-15",
        period_start="2026-01-01",
        period_end="2026-12-15",
        quality_score=quality,
        turnaround_score=4,
        communication_score=4,
        price_score=3,
    )


def test_weighted_score_and_outcome_bands() -> None:
    assert overall_score(5, 4, 4, 3) == Decimal("4.30")
    assert outcome_for(Decimal("4.30"), failed_orders=0) == "approved"
    assert outcome_for(Decimal("4.30"), failed_orders=1) == "conditional"
    assert outcome_for(Decimal("3.50"), failed_orders=0) == "conditional"
    assert outcome_for(Decimal("2.50"), failed_orders=0) == "suspended"
    assert outcome_for(Decimal("1.50"), failed_orders=0) == "rejected"


def test_evaluation_updates_approval_and_standing() -> None:
    with Store.open(":memory:") as store:
        supplier = create_subcontractor(store, actor=ACTOR, code="EXT-1", name="External Lab")
        evaluation = evaluate(store, supplier.id)
        assert evaluation.outcome == "approved"
        assert evaluation.overall_score == Decimal("4.30")
        assert evaluation.next_evaluation_on == date(2027, 12, 15)
        approval = get_approval(store, supplier.id)
        assert approval is not None
        assert approval.status == "approved"
        standing = supplier_standing(store, as_of=date(2026, 12, 20))
        assert standing[0].status == "approved"
        assert standing[0].evaluations == 1
        assert evaluations_due(store, as_of=date(2027, 11, 20))[0].subcontractor_code == "EXT-1"
        assert [row.code for row in list_evaluations(store, outcome="approved")] == ["EV-1"]
        with pytest.raises(ValidationError):
            evaluate(store, supplier.id, code="EV-2", quality=6)


def test_failed_order_caps_outcome_and_suspension_blocks_orders() -> None:
    with Store.open(":memory:") as store:
        supplier = create_subcontractor(store, actor=ACTOR, code="EXT-2", name="Risky Lab")
        job = make_job(store)
        order = send_job(
            store,
            actor=ACTOR,
            code="SUB-1",
            job_id=job.id,
            subcontractor_id=supplier.id,
            sent_on="2026-12-01",
            promised_on="2026-12-05",
        )
        return_order(
            store,
            actor=ACTOR,
            order_id=order.id,
            returned_on="2026-12-09",
            result="fail",
            certificate_ref="EXT-CERT-1",
        )
        evaluation = evaluate(store, supplier.id)
        assert evaluation.orders_considered == 1
        assert evaluation.late_orders == 1
        assert evaluation.failed_orders == 1
        assert evaluation.outcome == "conditional"
        poor = evaluate_supplier(
            store,
            actor=ACTOR,
            code="EV-POOR",
            subcontractor_id=supplier.id,
            evaluated_on="2026-12-20",
            period_start="2026-01-01",
            period_end="2026-12-20",
            quality_score=2,
            turnaround_score=2,
            communication_score=3,
            price_score=3,
        )
        assert poor.outcome == "suspended"
        second_job = make_job(store, code="JOB-2")
        with pytest.raises(BlockedError):
            send_job(
                store,
                actor=ACTOR,
                code="SUB-2",
                job_id=second_job.id,
                subcontractor_id=supplier.id,
                sent_on="2026-12-21",
            )
