"""Quality objective CLI: create, record, compute, breaches."""

import json
from pathlib import Path

import pytest

from helpers import run_command as _run


def test_objective_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(db, capsys, "init")[0] == 0
    code, out = _run(
        db,
        capsys,
        "objective create --actor alice --code KPI-1 --name Turnaround --metric-kind manual"
        " --direction higher --target-value 95 --threshold-value 90 --period monthly"
        " --owner alice --json",
    )
    assert code == 0
    objective_id = json.loads(out)["id"]
    code, out = _run(db, capsys, "objective breaches --json")
    assert json.loads(out)[0]["status"] == "missing"
    code, _ = _run(
        db,
        capsys,
        f"objective record {objective_id} --actor alice --period-start 2026-11-01"
        " --period-end 2026-11-30 --value 93 --on 2026-12-02",
    )
    assert code == 0
    code, out = _run(db, capsys, f"objective trend {objective_id} --json")
    assert json.loads(out)[0]["status"] == "warning"
    code, out = _run(db, capsys, f"objective measurements {objective_id} --json")
    assert json.loads(out)[0]["value"] == "93"
    code, out = _run(
        db,
        capsys,
        "objective create --actor alice --code KPI-NC --name 'NC count' --metric-kind nc_count"
        " --direction lower --target-value 2 --threshold-value 5 --period monthly"
        " --owner alice --json",
    )
    assert code == 0
    nc_id = json.loads(out)["id"]
    code, out = _run(
        db,
        capsys,
        f"objective compute {nc_id} --actor alice --period-start 2026-11-01"
        " --period-end 2026-11-30 --on 2026-12-02 --json",
    )
    assert code == 0
    assert json.loads(out)["value"] == "0"
    code, out = _run(db, capsys, "objective summary --json")
    assert {row["code"]: row["latest_status"] for row in json.loads(out)} == {
        "KPI-1": "warning",
        "KPI-NC": "met",
    }
    assert _run(db, capsys, f"objective retire {objective_id} --actor alice")[0] == 0
    code, out = _run(db, capsys, "objective list --active-only --json")
    assert [row["code"] for row in json.loads(out)] == ["KPI-NC"]
    code, out = _run(db, capsys, f"objective show {nc_id} --json")
    assert json.loads(out)["metric_kind"] == "nc_count"
