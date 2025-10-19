"""CAPA effectiveness checks: schedule, verdict, reopen, overdue."""

import json
from pathlib import Path

import pytest

from helpers import ACTOR, run_command
from truemark.capa_actions import complete_action, create_action, get_action, list_actions
from truemark.capa_verify import verify_action
from truemark.effectiveness import list_checks, overdue_checks, review_check, schedule_check
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store


def _verified_capa(store: Store, code: str = "CAPA-1") -> int:
    action = create_action(
        store,
        actor=ACTOR,
        code=code,
        kind="corrective",
        description="Fix label printer",
        owner="bob",
        due_on="2026-12-10",
    )
    complete_action(store, actor="bob", action_id=action.id, completed_on="2026-12-09")
    verify_action(store, actor="carol", action_id=action.id, verified_on="2026-12-10")
    return action.id


def _schedule(store: Store, capa_id: int, code: str = "EFF-1"):
    return schedule_check(
        store,
        actor=ACTOR,
        code=code,
        capa_action_id=capa_id,
        due_on="2027-01-10",
        criteria="No label reprints for a month",
        scheduled_on="2026-12-11",
    )


def test_schedule_requires_verified_capa(store: Store) -> None:
    action = create_action(
        store,
        actor=ACTOR,
        code="CAPA-OPEN",
        kind="preventive",
        description="Calibrate printer",
        owner="bob",
        due_on="2026-12-10",
    )
    with pytest.raises(BlockedError, match="not verified"):
        _schedule(store, action.id)
    check = _schedule(store, _verified_capa(store))
    assert check.status == "scheduled"
    assert [row.code for row in list_checks(store, status="scheduled")] == ["EFF-1"]
    overdue = overdue_checks(store, as_of="2027-01-15")
    assert [(row.code, row.days_overdue) for row in overdue] == [("EFF-1", 5)]


def test_effective_verdict(store: Store) -> None:
    check = _schedule(store, _verified_capa(store))
    with pytest.raises(BlockedError, match="must not be by the CAPA owner"):
        review_check(
            store, actor="bob", check_id=check.id, verdict="effective", reviewed_on="2027-01-10"
        )
    reviewed = review_check(
        store,
        actor="carol",
        check_id=check.id,
        verdict="effective",
        reviewed_on="2027-01-10",
        evidence="Zero reprints in January",
    )
    assert reviewed.status == "effective"
    assert overdue_checks(store, as_of="2027-02-01") == []


def test_ineffective_verdict_reopens(store: Store) -> None:
    capa_id = _verified_capa(store)
    check = _schedule(store, capa_id)
    with pytest.raises(ValidationError, match="needs reopen"):
        review_check(
            store, actor="carol", check_id=check.id, verdict="ineffective", reviewed_on="2027-01-10"
        )
    reviewed = review_check(
        store,
        actor="carol",
        check_id=check.id,
        verdict="ineffective",
        reviewed_on="2027-01-10",
        evidence="Reprints resumed",
        reopen_code="CAPA-2",
        reopen_owner="dave",
        reopen_due_on="2027-02-01",
    )
    assert reviewed.status == "ineffective"
    assert reviewed.reopened_action_id is not None
    reopened = get_action(store, reviewed.reopened_action_id)
    assert reopened.status == "open"
    assert reopened.owner == "dave"
    assert "effectiveness EFF-1 failed" in reopened.description
    assert [row.code for row in list_actions(store, status="open")] == ["CAPA-2"]


def test_effectiveness_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_command(db, capsys, "init")[0] == 0
    code, out = run_command(
        db,
        capsys,
        "capa create --actor alice --code CAPA-1 --kind corrective"
        " --description 'Fix printer' --owner bob --due-on 2026-12-10 --json",
    )
    assert code == 0
    capa_id = json.loads(out)["id"]
    assert run_command(db, capsys, f"capa complete {capa_id} --actor bob --on 2026-12-09")[0] == 0
    assert run_command(db, capsys, f"capa verify {capa_id} --actor carol --on 2026-12-10")[0] == 0
    code, out = run_command(
        db,
        capsys,
        f"capa effectiveness-schedule --actor alice --code EFF-1 --capa {capa_id}"
        " --due-on 2027-01-10 --criteria 'No reprints' --on 2026-12-11 --json",
    )
    assert code == 0
    check_id = json.loads(out)["id"]
    code, out = run_command(db, capsys, "capa effectiveness-overdue --as-of 2027-01-12 --json")
    assert json.loads(out)[0]["days_overdue"] == 2
    code, out = run_command(
        db,
        capsys,
        f"capa effectiveness-review {check_id} --actor carol --verdict effective"
        " --on 2027-01-12 --json",
    )
    assert code == 0
    assert json.loads(out)["status"] == "effective"
    code, out = run_command(db, capsys, "capa effectiveness-list --status effective --json")
    assert [row["code"] for row in json.loads(out)] == ["EFF-1"]
