"""Subcontracted calibration orders."""

import pytest

from helpers import ACTOR, make_completed_job, make_job
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.store import Store
from truemark.subcontract import (
    create_subcontractor,
    list_orders,
    list_subcontractors,
    overdue_orders,
    return_order,
    send_job,
)


def test_subcontract_send_return_and_overdue(store: Store) -> None:
    job = make_job(store, code="JOB-SUB")
    subcontractor = create_subcontractor(
        store,
        actor=ACTOR,
        code="EXT-LAB",
        name="External Lab",
        accreditation="ISO/IEC 17025",
    )
    assert [sub.code for sub in list_subcontractors(store)] == ["EXT-LAB"]
    order = send_job(
        store,
        actor=ACTOR,
        code="SUB-1",
        job_id=job.id,
        subcontractor_id=subcontractor.id,
        sent_on="2026-12-05",
        promised_on="2026-12-12",
    )
    assert order.status == "sent"
    with pytest.raises(BlockedError, match="already out"):
        send_job(
            store,
            actor=ACTOR,
            code="SUB-2",
            job_id=job.id,
            subcontractor_id=subcontractor.id,
            sent_on="2026-12-06",
        )
    assert [late.code for late in overdue_orders(store, as_of="2026-12-20")] == ["SUB-1"]
    returned = return_order(
        store,
        actor=ACTOR,
        order_id=order.id,
        returned_on="2026-12-18",
        result="pass",
        certificate_ref="EXT-CERT-9",
    )
    assert returned.status == "returned"
    assert returned.certificate_ref == "EXT-CERT-9"
    assert overdue_orders(store, as_of="2026-12-20") == []
    assert [item.code for item in list_orders(store, status="returned")] == ["SUB-1"]
    with pytest.raises(InvalidTransitionError):
        return_order(
            store,
            actor=ACTOR,
            order_id=order.id,
            returned_on="2026-12-19",
            result="pass",
            certificate_ref="EXT-CERT-10",
        )


def test_subcontract_refusals(store: Store) -> None:
    completed = make_completed_job(store)
    subcontractor = create_subcontractor(store, actor=ACTOR, code="EXT-2", name="Second Lab")
    with pytest.raises(BlockedError, match="cannot subcontract"):
        send_job(
            store,
            actor=ACTOR,
            code="SUB-X",
            job_id=completed.id,
            subcontractor_id=subcontractor.id,
            sent_on="2026-12-15",
        )
    job = make_job(store, code="JOB-SUB-2")
    with pytest.raises(ValidationError, match="must not be before"):
        send_job(
            store,
            actor=ACTOR,
            code="SUB-Y",
            job_id=job.id,
            subcontractor_id=subcontractor.id,
            sent_on="2026-12-10",
            promised_on="2026-12-01",
        )
    order = send_job(
        store,
        actor=ACTOR,
        code="SUB-Z",
        job_id=job.id,
        subcontractor_id=subcontractor.id,
        sent_on="2026-12-10",
    )
    with pytest.raises(ValidationError, match="result must be one of"):
        return_order(
            store,
            actor=ACTOR,
            order_id=order.id,
            returned_on="2026-12-12",
            result="ok",
            certificate_ref="REF-1",
        )
