import pytest

from helpers import ACTOR, make_customer, make_standard, make_technician
from test_procedure_points import add_point
from test_procedures import make_procedure
from truemark.errors import BlockedError, CompetencyError, ConflictError
from truemark.instruments import create_instrument
from truemark.jobs import apply_procedure, assign_job, create_job
from truemark.measurements import list_points
from truemark.specs import CalibrationJob
from truemark.store import Store


def make_typed_job(
    store: Store, *, level: int = 3, instrument_type: str = "caliper"
) -> CalibrationJob:
    customer = make_customer(store)
    instrument = create_instrument(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        code="CAL-1",
        description="Caliper",
        serial="SN-1",
        interval_months=12,
        instrument_type=instrument_type,
    )
    technician = make_technician(store, level=level)
    standard = make_standard(store)
    return create_job(
        store,
        actor=ACTOR,
        code="JOB-1",
        instrument_id=instrument.id,
        received_on="2026-12-01",
        technician_id=technician.id,
        standard_id=standard.id,
    )


def test_apply_copies_points_and_links_procedure() -> None:
    with Store.open(":memory:") as store:
        job = make_typed_job(store)
        procedure = make_procedure(store, level=3)
        add_point(store, procedure.id, "P2", sort_order=2)
        add_point(store, procedure.id, "P1", sort_order=1)
        applied = apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
        assert applied.procedure_id == procedure.id
        assert [p.label for p in list_points(store, job.id)] == ["P1", "P2"]
        with pytest.raises(ConflictError, match="already follows"):
            apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)


def test_apply_refuses_type_mismatch_and_empty_template() -> None:
    with Store.open(":memory:") as store:
        job = make_typed_job(store, instrument_type="thermometer")
        procedure = make_procedure(store)
        add_point(store, procedure.id, "P1")
        with pytest.raises(BlockedError, match="instrument type"):
            apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
    with Store.open(":memory:") as store:
        job = make_typed_job(store)
        procedure = make_procedure(store)
        with pytest.raises(BlockedError, match="no template points"):
            apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)


def test_competency_gate_at_apply_and_assign() -> None:
    with Store.open(":memory:") as store:
        job = make_typed_job(store, level=2)
        procedure = make_procedure(store, level=4)
        add_point(store, procedure.id, "P1")
        with pytest.raises(CompetencyError, match="below"):
            apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
        senior = make_technician(store, code="T02", level=5)
        assign_job(store, actor=ACTOR, job_id=job.id, technician_id=senior.id)
        apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
        junior = make_technician(store, code="T03", level=1)
        with pytest.raises(CompetencyError):
            assign_job(store, actor=ACTOR, job_id=job.id, technician_id=junior.id)
