"""Branch summary, consolidation reconciliation, overdue transfers."""

import pytest

from helpers import ACTOR, make_job, make_technician
from truemark.branches import create_branch
from truemark.branches_assign import (
    assign_job_branch,
    assign_standard_branch,
    assign_technician_branch,
)
from truemark.branches_report import branch_summary, consolidation, overdue_transfers
from truemark.branches_transfers import cancel_transfer, dispatch_transfer, list_transfers
from truemark.errors import InvalidTransitionError, ValidationError
from truemark.specs import ReferenceStandard
from truemark.store import Store


def _dispatch_standard(store: Store, standard_id: int, origin: int, dest: int, **kw: str):  # type: ignore[no-untyped-def]
    return dispatch_transfer(
        store,
        actor=ACTOR,
        code="TR-1",
        standard_id=standard_id,
        from_branch_id=origin,
        to_branch_id=dest,
        dispatched_on=kw.get("dispatched_on", "2026-12-10"),
        expected_on=kw.get("expected_on"),
    )


def test_branch_summary_counts_scoped_rows(store: Store, standard: ReferenceStandard) -> None:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    technician = make_technician(store)
    job = make_job(store, price_cents=20000)
    assign_technician_branch(store, actor=ACTOR, technician_id=technician.id, branch_id=cairo.id)
    assign_standard_branch(store, actor=ACTOR, standard_id=standard.id, branch_id=cairo.id)
    # Job's own technician/standard are unscoped, so scoping the job is allowed.
    assign_job_branch(store, actor=ACTOR, job_id=job.id, branch_id=cairo.id)
    summary = branch_summary(store, cairo.id, as_of="2026-12-16")
    assert summary.branch_code == "CAI-1"
    assert (summary.technicians, summary.standards) == (1, 1)
    assert (summary.open_jobs, summary.completed_jobs) == (1, 0)
    assert summary.overdue_jobs == 1  # promised 2026-12-15
    assert summary.open_job_value_cents == 20000
    assert summary.transfers_in_transit == 0


def test_consolidation_reconciles_with_unscoped(store: Store) -> None:
    create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    make_technician(store, code="T-UNSCOPED")
    rows = consolidation(store, as_of="2026-12-16")
    assert [r.branch_code for r in rows] == ["CAI-1", "UNSCOPED"]
    assert sum(r.technicians for r in rows) == 1
    assert rows[1].branch_id is None


def test_overdue_transfers_and_cancel(store: Store, standard: ReferenceStandard) -> None:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX-1", name="Alexandria")
    transfer = _dispatch_standard(store, standard.id, cairo.id, alex.id, expected_on="2026-12-12")
    overdue = overdue_transfers(store, as_of="2026-12-16", min_days=3)
    assert len(overdue) == 1
    assert overdue[0].days_in_transit == 6
    assert (overdue[0].from_branch_code, overdue[0].to_branch_code) == ("CAI-1", "ALX-1")
    assert overdue_transfers(store, as_of="2026-12-12", min_days=3) == []
    with pytest.raises(ValidationError):
        overdue_transfers(store, as_of="2026-12-16", min_days=-1)
    cancelled = cancel_transfer(store, actor=ACTOR, transfer_id=transfer.id, reason="courier lost")
    assert cancelled.status == "cancelled"
    assert overdue_transfers(store, as_of="2026-12-16") == []
    with pytest.raises(InvalidTransitionError):
        cancel_transfer(store, actor=ACTOR, transfer_id=transfer.id)


def test_list_transfers_filters(store: Store, standard: ReferenceStandard) -> None:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX-1", name="Alexandria")
    _dispatch_standard(store, standard.id, cairo.id, alex.id)
    assert [t.code for t in list_transfers(store)] == ["TR-1"]
    assert [t.code for t in list_transfers(store, status="in_transit", branch_id=alex.id)] == [
        "TR-1"
    ]
    assert list_transfers(store, status="received") == []
    with pytest.raises(ValidationError):
        list_transfers(store, status="lost")
