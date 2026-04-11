"""Subcontracted calibration orders."""

import pytest

from helpers import ACTOR, make_completed_job, make_job
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.store import Store
from truemark.subcontract import (
    SubcontractOrder,
    create_subcontractor,
    list_orders,
    list_subcontractors,
    overdue_orders,
    return_order,
    send_job,
)


def _send(
    store: Store,
    code: str,
    job_id: int,
    subcontractor_id: int,
    sent_on: str,
    promised_on: str | None = None,
) -> SubcontractOrder:
    return send_job(
        store,
        actor=ACTOR,
        code=code,
        job_id=job_id,
        subcontractor_id=subcontractor_id,
        sent_on=sent_on,
        promised_on=promised_on,
    )


def _return(store: Store, order_id: int, on: str, result: str, ref: str) -> SubcontractOrder:
    return return_order(
        store, actor=ACTOR, order_id=order_id, returned_on=on, result=result, certificate_ref=ref
    )


def test_subcontract_send_return_and_overdue(store: Store) -> None:
    job = make_job(store, code="JOB-SUB")
    subcontractor = create_subcontractor(
        store, actor=ACTOR, code="EXT-LAB", name="External Lab", accreditation="ISO/IEC 17025"
    )
    assert [sub.code for sub in list_subcontractors(store)] == ["EXT-LAB"]
    order = _send(store, "SUB-1", job.id, subcontractor.id, "2026-12-05", "2026-12-12")
    assert order.status == "sent"
    with pytest.raises(BlockedError, match="already out"):
        _send(store, "SUB-2", job.id, subcontractor.id, "2026-12-06")
    assert [late.code for late in overdue_orders(store, as_of="2026-12-20")] == ["SUB-1"]
    returned = _return(store, order.id, "2026-12-18", "pass", "EXT-CERT-9")
    assert returned.status == "returned"
    assert returned.certificate_ref == "EXT-CERT-9"
    assert overdue_orders(store, as_of="2026-12-20") == []
    assert [item.code for item in list_orders(store, status="returned")] == ["SUB-1"]
    with pytest.raises(InvalidTransitionError):
        _return(store, order.id, "2026-12-19", "pass", "EXT-CERT-10")


def test_subcontract_refusals(store: Store) -> None:
    completed = make_completed_job(store)
    subcontractor = create_subcontractor(store, actor=ACTOR, code="EXT-2", name="Second Lab")
    with pytest.raises(BlockedError, match="cannot subcontract"):
        _send(store, "SUB-X", completed.id, subcontractor.id, "2026-12-15")
    job = make_job(store, code="JOB-SUB-2")
    with pytest.raises(ValidationError, match="must not be before"):
        _send(store, "SUB-Y", job.id, subcontractor.id, "2026-12-10", "2026-12-01")
    order = _send(store, "SUB-Z", job.id, subcontractor.id, "2026-12-10")
    with pytest.raises(ValidationError, match="result must be one of"):
        _return(store, order.id, "2026-12-12", "ok", "REF-1")
