"""Uncertainty budget register and understated-point reports."""

from decimal import Decimal

from helpers import ACTOR
from test_apply_procedure import make_typed_job
from test_procedure_points import add_point
from test_procedures import make_procedure
from truemark.budgets import add_component
from truemark.jobs import apply_procedure
from truemark.reports_uncertainty import budget_register, understated_points
from truemark.store import Store
from truemark.uncertainty import ComponentKind, Distribution


def seed_budget(store: Store, procedure_id: int) -> None:
    for name, kind, estimate in (
        ("repeatability", ComponentKind.TYPE_A, "0.03"),
        ("reference", ComponentKind.TYPE_B, "0.04"),
    ):
        add_component(
            store,
            actor=ACTOR,
            procedure_id=procedure_id,
            name=name,
            kind=kind,
            distribution=Distribution.NORMAL,
            estimate=estimate,
        )


def test_budget_register_shows_dominant_and_blanks(store: Store) -> None:
    procedure = make_procedure(store)
    add_point(store, procedure.id, "P1")
    make_procedure(store, code="PROC-EMPTY")
    seed_budget(store, procedure.id)
    entries = {entry.procedure_code: entry for entry in budget_register(store)}
    cal = entries["PROC-CAL"]
    assert cal.components == 2
    assert cal.unit == "mm"
    assert cal.combined_uncertainty == Decimal("0.05")
    assert cal.expanded_uncertainty == Decimal("0.1")
    assert cal.dominant_component == "reference"
    empty = entries["PROC-EMPTY"]
    assert empty.components == 0
    assert empty.combined_uncertainty is None
    assert empty.dominant_component == ""


def test_understated_points_flag_open_jobs_only(store: Store) -> None:
    job = make_typed_job(store)
    procedure = make_procedure(store)
    add_point(store, procedure.id, "P1")  # point uncertainty 0.1
    seed_budget(store, procedure.id)  # expanded 0.1: not understated
    apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
    assert understated_points(store) == []
    add_component(
        store,
        actor=ACTOR,
        procedure_id=procedure.id,
        name="temperature",
        kind=ComponentKind.TYPE_B,
        distribution=Distribution.NORMAL,
        estimate="0.12",
    )
    flagged = understated_points(store)
    assert len(flagged) == 1
    assert flagged[0].job_code == "JOB-1"
    assert flagged[0].point_uncertainty == Decimal("0.1")
    assert flagged[0].budget_expanded_uncertainty > Decimal("0.1")
