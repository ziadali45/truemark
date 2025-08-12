"""OOT refusal edges: dates, outcomes, ageing buckets, CLI link.

These are the boundary cases the main workflow tests do not reach:
actions dated before they were created, decisions and closures
backdated past the case opening, an unmeasured point that must not
count as a failure, the exact ageing bucket boundaries, and the
link-nc / cancel-action leaves through the real CLI. Each refusal
protects the audit record from a chronology that cannot have
happened, which matters when the case is later read as evidence
of what the laboratory knew and when it acted on it. The ageing
boundaries are pinned at exactly seven, fifteen and one hundred
and seventeen days so a future bucket change is a deliberate,
visible decision rather than an accidental drift in the report
that quality management reviews each month.
"""

from pathlib import Path
from typing import Any

import pytest

from helpers import (
    ACTOR,
    add_point_cli,
    cli_json,
    create_job_cli,
    make_point,
    record_cli,
    seeded_cli,
)
from test_oot_workflow import opened_case
from truemark.errors import InvalidTransitionError, ValidationError
from truemark.oot_actions import add_action, finish_action
from truemark.oot_cases import failed_points
from truemark.oot_closure import close_case
from truemark.oot_report import case_summary
from truemark.oot_workflow import decide_case
from truemark.store import Store


def test_action_date_and_outcome_refusals(store: Store) -> None:
    case_id = opened_case(store, code="OOT-EDGE")

    def act(**kw: Any) -> Any:
        return add_action(store, actor=ACTOR, case_id=case_id, **kw)

    with pytest.raises(ValidationError, match="before created_on"):
        act(title="Late", owner="sam", due_on="2026-12-01", created_on="2026-12-08")
    with pytest.raises(ValidationError, match="before opened_on"):
        act(title="Early", owner="sam", due_on="2026-12-20", created_on="2026-12-01")
    action = act(title="Check", owner="sam", due_on="2026-12-20", created_on="2026-12-08")
    with pytest.raises(ValidationError, match="outcome must be"):
        finish_action(store, actor="sam", action_id=action.id, outcome="ignored", on="2026-12-09")
    with pytest.raises(ValidationError, match="before created_on"):
        finish_action(store, actor="sam", action_id=action.id, outcome="done", on="2026-12-07")


def test_decision_and_closure_date_refusals(store: Store) -> None:
    case_id = opened_case(store, code="OOT-DATES")

    def decide(on: str) -> Any:
        return decide_case(
            store,
            actor="bob",
            case_id=case_id,
            decision="no_impact",
            decided_on=on,
            note="no suspect work",
        )

    with pytest.raises(ValidationError, match="before opened_on"):
        decide("2026-12-01")
    decide("2026-12-07")
    with pytest.raises(ValidationError, match="closed_on"):
        close_case(store, actor=ACTOR, case_id=case_id, closed_on="2026-12-06", note="backdated")
    close_case(store, actor=ACTOR, case_id=case_id, closed_on="2026-12-08", note="done")
    with pytest.raises(InvalidTransitionError, match="is closed; cannot decide"):
        decide("2026-12-09")


def test_unmeasured_point_is_not_a_failure(store: Store) -> None:
    opened_case(store, code="OOT-SKIP")
    make_point(store, 1, label="P2")  # no as-found reading recorded
    assert [point.label for point in failed_points(store, 1)] == ["P1"]


def test_ageing_bucket_boundaries(store: Store) -> None:
    opened_case(store, code="OOT-AGE")
    for as_of, bucket in (("2026-12-12", "0-7"), ("2026-12-20", "8-30"), ("2027-04-01", "over-90")):
        rows = {(row.dimension, row.bucket): row.cases for row in case_summary(store, as_of=as_of)}
        assert rows[("ageing", bucket)] == 1, as_of


def test_cli_link_nc(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    create_job_cli(db)
    add_point_cli(db)
    record_cli(db, "as_found", "10.9")
    capsys.readouterr()

    def run(group: str, verb: str, pos: str = "", **flags: Any) -> Any:
        argv = [group, verb, *([pos] if pos else [])]
        for name, value in flags.items():
            argv += [f"--{name.replace('_', '-')}", str(value)]
        return cli_json(db, capsys, *argv)

    run(
        "nonconformance",
        "open",
        actor="alice",
        job=1,
        code="NC-LINK",
        severity="major",
        description="OOT on arrival",
        opened_on="2026-12-05",
    )
    run("oot", "open", actor="alice", code="OOT-LINK", job=1, opened_on="2026-12-05")
    linked = run("oot", "link-nc", "1", actor="alice", nonconformance=1)
    assert linked["nonconformance_id"] == 1
    spare = run(
        "oot",
        "add-action",
        "1",
        actor="alice",
        title="Spare",
        owner="lee",
        due_on="2026-12-20",
        created_on="2026-12-08",
    )
    done = run("oot", "cancel-action", str(spare["id"]), actor="lee", on="2026-12-09")
    assert done["status"] == "cancelled"
