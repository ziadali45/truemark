"""Certificate uncertainty snapshots and decision-rule recording."""

from datetime import date
from decimal import Decimal

from helpers import ACTOR, make_completed_job
from test_apply_procedure import make_typed_job
from test_procedure_points import add_point
from test_procedures import make_procedure
from truemark.budgets import add_component, list_components, remove_component
from truemark.certificates import issue_certificate, list_snapshot_components
from truemark.jobs import apply_procedure
from truemark.jobs_lifecycle import transition_job
from truemark.measurements import list_points, record_reading
from truemark.specs import Decision, JobStatus
from truemark.store import Store
from truemark.uncertainty import ComponentKind, Distribution


def completed_procedure_job(store: Store, *, as_left: str = "10.45") -> tuple[int, int]:
    job = make_typed_job(store)
    procedure = make_procedure(store)
    add_point(store, procedure.id, "P1")
    for name, kind, estimate, source in (
        ("repeatability", ComponentKind.TYPE_A, "0.03", "repeated readings"),
        ("reference", ComponentKind.TYPE_B, "0.04", ""),
    ):
        add_component(
            store,
            actor=ACTOR,
            procedure_id=procedure.id,
            name=name,
            kind=kind,
            distribution=Distribution.NORMAL,
            estimate=estimate,
            source=source,
        )
    apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
    point_id = list_points(store, job.id)[0].id
    record_reading(store, actor=ACTOR, point_id=point_id, phase="as_found", value="10.9")
    record_reading(store, actor=ACTOR, point_id=point_id, phase="as_left", value=as_left)
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job.id, target=target)
    transition_job(
        store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
    )
    return job.id, procedure.id


def test_certificate_snapshots_budget_and_rule(store: Store) -> None:
    job_id, _procedure_id = completed_procedure_job(store)
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job_id, number="CERT-1", issued_on="2026-12-11"
    )
    # 10.45 with u=0.1 straddles the 10.5 limit guard-banded.
    assert certificate.result is Decision.INDETERMINATE
    assert certificate.decision_rule == "guard_band"
    assert certificate.combined_uncertainty == Decimal("0.05")
    assert certificate.expanded_uncertainty == Decimal("0.1")
    assert certificate.coverage_factor == Decimal("2")
    assert certificate.uncertainty_unit == "mm"
    snapshot = list_snapshot_components(store, certificate.id)
    assert [item.name for item in snapshot] == ["reference", "repeatability"]
    assert snapshot[1].source == "repeated readings"
    assert snapshot[1].standard_uncertainty == Decimal("0.03")


def test_snapshot_survives_budget_edits(store: Store) -> None:
    job_id, procedure_id = completed_procedure_job(store, as_left="10.1")
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job_id, number="CERT-1", issued_on="2026-12-11"
    )
    component_id = next(
        item.id
        for item in list_components(store, procedure_id)
        if item.component.name == "reference"
    )
    remove_component(store, actor=ACTOR, component_id=component_id)
    assert len(list_snapshot_components(store, certificate.id)) == 2
    assert certificate.combined_uncertainty == Decimal("0.05")


def test_certificate_without_budget_snapshots_empty(store: Store) -> None:
    job = make_completed_job(store)
    certificate = issue_certificate(
        store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11"
    )
    assert certificate.combined_uncertainty is None
    assert certificate.expanded_uncertainty is None
    assert list_snapshot_components(store, certificate.id) == []
