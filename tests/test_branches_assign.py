"""Branch assignment rules: mismatch, transit and closed jobs."""

import pytest

from helpers import ACTOR, make_standard, make_technician
from truemark.branches import create_branch, set_branch_active
from truemark.branches_assign import (
    assign_job_branch,
    assign_standard_branch,
    assign_technician_branch,
)
from truemark.errors import BlockedError
from truemark.specs import CalibrationJob
from truemark.store import Store


def test_assign_and_unassign_technician(store: Store) -> None:
    branch = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    technician = make_technician(store)
    result = assign_technician_branch(
        store, actor=ACTOR, technician_id=technician.id, branch_id=branch.id
    )
    assert result.branch_code == "CAI-1"
    assert result.entity_code == technician.code
    cleared = assign_technician_branch(
        store, actor=ACTOR, technician_id=technician.id, branch_id=None
    )
    assert cleared.branch_id is None and cleared.branch_code == ""
    actions = [e.action for e in store.list_audit(entity_type="technician")]
    assert actions.count("technician.branch") == 2


def test_assign_to_inactive_branch_refused(store: Store) -> None:
    branch = create_branch(store, actor=ACTOR, code="OLD", name="Old site")
    set_branch_active(store, actor=ACTOR, branch_id=branch.id, active=False)
    technician = make_technician(store)
    with pytest.raises(BlockedError, match="inactive"):
        assign_technician_branch(
            store, actor=ACTOR, technician_id=technician.id, branch_id=branch.id
        )


def test_job_branch_mismatch_with_technician_refused(store: Store, job: CalibrationJob) -> None:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX-1", name="Alexandria")
    assert job.technician_id is not None
    assign_technician_branch(store, actor=ACTOR, technician_id=job.technician_id, branch_id=alex.id)
    with pytest.raises(BlockedError, match="belongs to branch ALX-1, not CAI-1"):
        assign_job_branch(store, actor=ACTOR, job_id=job.id, branch_id=cairo.id)
    ok = assign_job_branch(store, actor=ACTOR, job_id=job.id, branch_id=alex.id)
    assert ok.branch_code == "ALX-1"


def test_job_branch_mismatch_with_standard_refused(store: Store, job: CalibrationJob) -> None:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    giza = create_branch(store, actor=ACTOR, code="GIZ-1", name="Giza")
    assert job.standard_id is not None
    assign_standard_branch(store, actor=ACTOR, standard_id=job.standard_id, branch_id=giza.id)
    with pytest.raises(BlockedError, match=r"standard .* belongs to branch GIZ-1"):
        assign_job_branch(store, actor=ACTOR, job_id=job.id, branch_id=cairo.id)


def test_completed_job_cannot_move_branch(store: Store, job: CalibrationJob) -> None:
    branch = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    store.execute("UPDATE calibration_jobs SET status = 'completed' WHERE id = ?", (job.id,))
    with pytest.raises(BlockedError, match="completed"):
        assign_job_branch(store, actor=ACTOR, job_id=job.id, branch_id=branch.id)


def test_standard_in_transit_cannot_be_reassigned(store: Store) -> None:
    cairo = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    alex = create_branch(store, actor=ACTOR, code="ALX-1", name="Alexandria")
    standard = make_standard(store)
    store.execute(
        "INSERT INTO branch_transfers (code, entity_kind, standard_id, from_branch_id,"
        " to_branch_id, dispatched_on, dispatched_by) VALUES (?, 'standard', ?, ?, ?, ?, ?)",
        ("TR-1", standard.id, cairo.id, alex.id, "2026-12-20", ACTOR),
    )
    with pytest.raises(BlockedError, match="in transit"):
        assign_standard_branch(store, actor=ACTOR, standard_id=standard.id, branch_id=alex.id)
