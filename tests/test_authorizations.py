"""Procedure authorizations and the assignment gate."""

from datetime import date

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_job, make_technician
from truemark.authorizations import authorize, require_authorized, set_authorization_status
from truemark.authorizations_report import authorization_matrix, unauthorized_procedures
from truemark.errors import BlockedError, CompetencyError
from truemark.jobs import apply_procedure, assign_job
from truemark.procedures import add_procedure_point, create_procedure
from truemark.store import Store


def _procedure(store: Store, code: str = "SOP-CAL", level: int = 2) -> int:
    procedure = create_procedure(
        store,
        actor=ACTOR,
        code=code,
        name="Caliper SOP",
        instrument_type="caliper",
        required_competency=level,
    )
    add_procedure_point(
        store,
        actor=ACTOR,
        procedure_id=procedure.id,
        label="10 mm",
        nominal="10",
        unit="mm",
        tolerance_plus="0.1",
        tolerance_minus="0.1",
        uncertainty="0.01",
    )
    return procedure.id


def test_authorization_blocks_assignment_when_expired(store: Store) -> None:
    customer = make_customer(store)
    make_instrument(store, customer.id)
    tech = make_technician(store, level=3)
    other = make_technician(store, code="T02", level=3)
    procedure_id = _procedure(store)
    job = make_job(store)
    job2 = make_job(store, code="JOB-2")
    apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure_id)
    apply_procedure(store, actor=ACTOR, job_id=job2.id, procedure_id=procedure_id)
    # No authorizations yet: assignment stays open.
    assign_job(store, actor=ACTOR, job_id=job.id, technician_id=other.id)
    auth = authorize(
        store,
        actor=ACTOR,
        technician_id=tech.id,
        procedure_id=procedure_id,
        authorized_on="2025-01-01",
        expires_on="2025-12-31",
    )
    with pytest.raises(CompetencyError, match="not currently authorized"):
        assign_job(store, actor=ACTOR, job_id=job2.id, technician_id=tech.id)
    with pytest.raises(CompetencyError):
        require_authorized(store, other.id, procedure_id, on=date(2026, 6, 1))
    authorize(
        store,
        actor=ACTOR,
        technician_id=tech.id,
        procedure_id=procedure_id,
        authorized_on="2026-01-01",
        expires_on="2027-01-01",
    )
    assigned = assign_job(store, actor=ACTOR, job_id=job2.id, technician_id=tech.id)
    assert assigned.technician_id == tech.id
    matrix = authorization_matrix(store, as_of="2026-06-01")
    assert [row.current for row in matrix] == [False, True]
    assert unauthorized_procedures(store, as_of="2026-06-01") == []
    suspended = set_authorization_status(
        store, actor=ACTOR, authorization_id=auth.id, status="suspended", reason="Investigation"
    )
    assert suspended.status == "suspended"
    revoked = set_authorization_status(
        store, actor=ACTOR, authorization_id=auth.id, status="revoked", reason="Withdrawn"
    )
    assert revoked.status == "revoked"
    with pytest.raises(BlockedError, match="cannot be reinstated"):
        set_authorization_status(store, actor=ACTOR, authorization_id=auth.id, status="active")


def test_authorize_requires_competency_level(store: Store) -> None:
    junior = make_technician(store, code="T09", level=1)
    procedure_id = _procedure(store, code="SOP-HARD", level=4)
    with pytest.raises(CompetencyError, match="below"):
        authorize(
            store,
            actor=ACTOR,
            technician_id=junior.id,
            procedure_id=procedure_id,
            authorized_on="2026-01-01",
            expires_on="2027-01-01",
        )
    assert unauthorized_procedures(store, as_of="2026-06-01") == []
