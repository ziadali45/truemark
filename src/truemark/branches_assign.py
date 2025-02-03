"""Assigning technicians, standards and jobs to branches.

Assignment is explicit and audited. A job scoped to a branch may
only use a technician and a reference standard scoped to the same
branch (or unscoped, for shared/head-office resources); a mismatch
is refused rather than silently producing cross-site work with no
custody record. Moving an entity between branches is a new
assignment with its own audit entry, never an edit of history.
"""

from typing import NamedTuple

from truemark import records
from truemark.branches import Branch, require_active_branch
from truemark.errors import BlockedError
from truemark.jobs import get_job
from truemark.standards import get_standard
from truemark.store import Store
from truemark.technicians import get_technician


class BranchAssignment(NamedTuple):
    entity_kind: str
    entity_id: int
    entity_code: str
    branch_id: int | None
    branch_code: str


def _branch_code(store: Store, branch_id: int | None) -> str:
    if branch_id is None:
        return ""
    row = records.require_row(
        store, "SELECT code FROM branches WHERE id = ?", (branch_id,), "branch not found"
    )
    return str(row["code"])


def _assign(
    store: Store,
    *,
    actor: str,
    table: str,
    entity_kind: str,
    entity_id: int,
    entity_code: str,
    branch_id: int | None,
) -> BranchAssignment:
    branch: Branch | None = None
    if branch_id is not None:
        branch = require_active_branch(store, branch_id)
    with store.mutation(actor) as actor:
        store.execute(f"UPDATE {table} SET branch_id = ? WHERE id = ?", (branch_id, entity_id))
        detail = f"{entity_code} -> {branch.code if branch else 'unscoped'}"
        records.audit_change(store, actor, f"{entity_kind}.branch", entity_kind, entity_id, detail)
    return BranchAssignment(
        entity_kind=entity_kind,
        entity_id=entity_id,
        entity_code=entity_code,
        branch_id=branch_id,
        branch_code=branch.code if branch else "",
    )


def assign_technician_branch(
    store: Store, *, actor: str, technician_id: int, branch_id: int | None
) -> BranchAssignment:
    technician = get_technician(store, technician_id)
    if not technician.active:
        raise BlockedError(f"technician {technician.code} is inactive")
    return _assign(
        store,
        actor=actor,
        table="technicians",
        entity_kind="technician",
        entity_id=technician_id,
        entity_code=technician.code,
        branch_id=branch_id,
    )


def assign_standard_branch(
    store: Store, *, actor: str, standard_id: int, branch_id: int | None
) -> BranchAssignment:
    standard = get_standard(store, standard_id)
    if not standard.active:
        raise BlockedError(f"standard {standard.code} is inactive")
    in_transit = store.query_one(
        "SELECT code FROM branch_transfers WHERE standard_id = ? AND status = 'in_transit'",
        (standard_id,),
    )
    if in_transit is not None:
        raise BlockedError(
            f"standard {standard.code} is in transit under {in_transit['code']};"
            " receive the transfer instead of reassigning"
        )
    return _assign(
        store,
        actor=actor,
        table="reference_standards",
        entity_kind="standard",
        entity_id=standard_id,
        entity_code=standard.code,
        branch_id=branch_id,
    )


def assign_job_branch(
    store: Store, *, actor: str, job_id: int, branch_id: int | None
) -> BranchAssignment:
    job = get_job(store, job_id)
    if job.status.value in ("completed", "cancelled"):
        raise BlockedError(f"job {job.code} is {job.status.value} and cannot move branch")
    if branch_id is not None:
        _check_job_resources(store, job_id, branch_id)
    return _assign(
        store,
        actor=actor,
        table="calibration_jobs",
        entity_kind="job",
        entity_id=job_id,
        entity_code=job.code,
        branch_id=branch_id,
    )


def _check_job_resources(store: Store, job_id: int, branch_id: int) -> None:
    row = records.require_row(
        store,
        "SELECT t.code AS tech_code, t.branch_id AS tech_branch,"
        " s.code AS std_code, s.branch_id AS std_branch"
        " FROM calibration_jobs j"
        " LEFT JOIN technicians t ON t.id = j.technician_id"
        " LEFT JOIN reference_standards s ON s.id = j.standard_id"
        " WHERE j.id = ?",
        (job_id,),
        f"job not found: {job_id}",
    )
    target = _branch_code(store, branch_id)
    if row["tech_branch"] is not None and int(row["tech_branch"]) != branch_id:
        raise BlockedError(
            f"technician {row['tech_code']} belongs to branch"
            f" {_branch_code(store, int(row['tech_branch']))}, not {target}"
        )
    if row["std_branch"] is not None and int(row["std_branch"]) != branch_id:
        raise BlockedError(
            f"standard {row['std_code']} belongs to branch"
            f" {_branch_code(store, int(row['std_branch']))}, not {target}"
        )
