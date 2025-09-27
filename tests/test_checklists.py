"""Procedure execution checklists: templates, sign-off, completion gate."""

from datetime import date
from pathlib import Path

import pytest

from helpers import ACTOR, cli_json, complete_job, drain, make_job, run_cli
from test_apply_procedure import make_typed_job
from test_procedure_points import add_point
from test_procedures import make_procedure
from truemark import checklists as chk
from truemark.checklists import add_step, create_template, list_steps, start_checklist
from truemark.checklists_execution import ChecklistSignoff, list_signoffs, sign_step
from truemark.checklists_report import job_progress, open_checklists
from truemark.errors import BlockedError, ChecklistIncompleteError, ConflictError, ValidationError
from truemark.jobs import apply_procedure
from truemark.jobs_lifecycle import transition_job
from truemark.specs import JobStatus
from truemark.store import Store


def _template_with_steps(store: Store, procedure_id: int) -> int:
    template = create_template(
        store, actor=ACTOR, code="CHK-CAL", procedure_id=procedure_id, name="Bench checks"
    )
    add_step(store, actor=ACTOR, template_id=template.id, title="Clean jaws")
    add_step(store, actor=ACTOR, template_id=template.id, title="Zero check")
    add_step(store, actor=ACTOR, template_id=template.id, title="Photo", required=False)
    return template.id


def _applied(store: Store) -> tuple[int, int, int]:
    """Job, template and started-checklist ids for an applied procedure."""
    job = make_typed_job(store)
    procedure = make_procedure(store)
    add_point(store, procedure.id, "P1")
    template_id = _template_with_steps(store, procedure.id)
    apply_procedure(store, actor=ACTOR, job_id=job.id, procedure_id=procedure.id)
    return job.id, template_id, job_progress(store, job.id)[0].job_checklist_id


def _sign(
    store: Store,
    checklist_id: int,
    step_id: int,
    result: str,
    *,
    actor: str = ACTOR,
    on: str = "2026-12-05",
    note: str = "",
) -> ChecklistSignoff:
    kwargs = {"actor": actor, "job_checklist_id": checklist_id, "step_id": step_id}
    return sign_step(store, result=result, on=on, note=note, **kwargs)


def test_template_and_step_validation(store: Store) -> None:
    procedure = make_procedure(store)
    template_id = _template_with_steps(store, procedure.id)
    steps = list_steps(store, template_id)
    assert [(s.position, s.title, s.required) for s in steps] == [
        (1, "Clean jaws", True),
        (2, "Zero check", True),
        (3, "Photo", False),
    ]
    assert chk.get_template_by_code(store, "CHK-CAL").procedure_id == procedure.id
    with pytest.raises(ConflictError, match="already exists"):
        add_step(store, actor=ACTOR, template_id=template_id, title="Clean jaws")
    with pytest.raises(ConflictError, match="position 1"):
        add_step(store, actor=ACTOR, template_id=template_id, title="Other", position=1)
    with pytest.raises(ValidationError, match="position"):
        add_step(store, actor=ACTOR, template_id=template_id, title="Other", position=0)
    chk.set_template_active(store, actor=ACTOR, template_id=template_id, active=False)
    with pytest.raises(BlockedError, match="inactive"):
        add_step(store, actor=ACTOR, template_id=template_id, title="Late step")


def test_apply_starts_checklist_and_gate_blocks_completion(store: Store) -> None:
    job_id, template_id, checklist_id = _applied(store)
    progress = job_progress(store, job_id)[0]
    assert (progress.required_steps, progress.outstanding_steps) == (2, 2)
    assert progress.next_step == "Clean jaws"
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job_id, target=target)
    with pytest.raises(ChecklistIncompleteError, match="Clean jaws"):
        transition_job(
            store, actor=ACTOR, job_id=job_id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
        )
    steps = list_steps(store, template_id)
    with pytest.raises(BlockedError, match="must be signed before"):
        _sign(store, checklist_id, steps[1].id, "pass")
    _sign(store, checklist_id, steps[0].id, "pass")
    with pytest.raises(ValidationError, match="requires a note"):
        _sign(store, checklist_id, steps[1].id, "na")
    _sign(store, checklist_id, steps[1].id, "na", on="2026-12-06", note="no zero drift")
    assert chk.get_job_checklist(store, checklist_id).status == "completed"
    assert open_checklists(store) == []
    done = transition_job(
        store, actor=ACTOR, job_id=job_id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
    )
    assert done.status is JobStatus.COMPLETED


def test_failed_step_blocks_until_corrected(store: Store) -> None:
    job_id, template_id, checklist_id = _applied(store)
    first = list_steps(store, template_id)[0]
    _sign(
        store,
        checklist_id,
        first.id,
        "fail",
        actor="bob",
        on="2026-12-03",
        note="jaws contaminated",
    )
    progress = job_progress(store, job_id)[0]
    assert (progress.failed_steps, progress.outstanding_steps) == (1, 2)
    corrected = _sign(
        store, checklist_id, first.id, "pass", on="2026-12-04", note="cleaned and rechecked"
    )
    assert corrected.signed_by == ACTOR
    assert len(list_signoffs(store, checklist_id)) == 1
    assert job_progress(store, job_id)[0].failed_steps == 0


def test_start_requires_matching_procedure(store: Store) -> None:
    job = make_job(store)
    template_id = _template_with_steps(store, make_procedure(store).id)
    with pytest.raises(BlockedError, match="follows procedure None"):
        start_checklist(store, actor=ACTOR, job_id=job.id, template_id=template_id, on="2026-12-02")
    complete_job(store, job.id)
    with pytest.raises(BlockedError, match="completed"):
        start_checklist(store, actor=ACTOR, job_id=job.id, template_id=template_id, on="2026-12-02")


def test_checklist_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create = ["procedure", "create", "--actor", "alice", "--code", "PROC-CAL"]
    create += ["--name", "Caliper", "--type", "caliper", "--required-level", "3"]
    assert run_cli(lab_db, *create) == 0
    drain(capsys)
    argv = ["checklist", "template-create", "--actor", "alice", "--code", "CHK-1"]
    template = cli_json(lab_db, capsys, *argv, "--procedure", "1", "--name", "Bench")
    assert template["code"] == "CHK-1"
    for title in ("Clean", "Zero"):
        step = ["checklist", "step-add", "1", "--actor", "alice", "--title", title]
        assert run_cli(lab_db, *step) == 0
        drain(capsys)
    steps = cli_json(lab_db, capsys, "checklist", "steps", "1")
    assert [step["title"] for step in steps] == ["Clean", "Zero"]
    assert cli_json(lab_db, capsys, "checklist", "report") == []
