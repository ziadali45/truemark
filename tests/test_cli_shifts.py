"""Shift handover CLI: create, acknowledge, overdue, summary."""

import json
import shlex
from pathlib import Path

import pytest

from truemark.cli import main


def _run(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> tuple[int, str]:
    code = main(["--db", str(db), *shlex.split(command)])
    return code, capsys.readouterr().out


def test_shift_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(db, capsys, "init")[0] == 0
    code, out = _run(db, capsys, "branch create --actor alice --code MAIN --name 'Main lab' --json")
    assert code == 0
    branch_id = json.loads(out)["id"]
    code, out = _run(
        db,
        capsys,
        f"shift create --actor alice --code HO-1 --branch {branch_id} --shift-date 2026-12-20"
        " --shift-kind day --outgoing-lead alice --incoming-lead bob --json",
    )
    assert code == 0
    handover_id = json.loads(out)["id"]
    code, out = _run(
        db,
        capsys,
        f"shift add-item {handover_id} --actor alice --title 'Chamber alarm'"
        " --priority critical --json",
    )
    assert code == 0
    item_id = json.loads(out)["id"]
    # Only the incoming lead may acknowledge.
    assert (
        _run(db, capsys, f"shift acknowledge {handover_id} --actor alice --on 2026-12-20")[0] == 1
    )
    code, out = _run(db, capsys, "shift overdue --as-of 2026-12-22 --json")
    assert code == 0
    assert json.loads(out)[0]["critical_items"] == 1
    assert _run(db, capsys, f"shift acknowledge {handover_id} --actor bob --on 2026-12-20")[0] == 0
    code, _ = _run(
        db,
        capsys,
        f"shift resolve-item {item_id} --actor bob --on 2026-12-21 --note 'Logger replaced'",
    )
    assert code == 0
    code, out = _run(db, capsys, f"shift items {handover_id} --json")
    assert json.loads(out)[0]["status"] == "resolved"
    assert _run(db, capsys, f"shift close {handover_id} --actor bob --on 2026-12-21")[0] == 0
    code, out = _run(db, capsys, "shift summary --json")
    assert json.loads(out)[0]["closed"] == 1
    code, out = _run(db, capsys, "shift list --status closed --json")
    assert [row["code"] for row in json.loads(out)] == ["HO-1"]
    code, out = _run(db, capsys, f"shift show {handover_id} --json")
    assert json.loads(out)["status"] == "closed"
