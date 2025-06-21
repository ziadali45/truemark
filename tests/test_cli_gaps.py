import os
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_job_cli, drain
from helpers import run_cli as run
from test_cli_billing import cli_json_error

ROOT = Path(__file__).resolve().parents[1]


def test_module_entry_point_version() -> None:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    result = subprocess.run(
        [sys.executable, "-m", "truemark", "--version"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == "truemark 0.4.0"


def test_job_assign_and_bad_status(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    create_job_cli(db, assigned=False)
    drain(capsys)
    payload = cli_json(
        db,
        capsys,
        "job",
        "assign",
        "1",
        "--actor",
        "alice",
        "--technician",
        "1",
        "--standard",
        "1",
    )
    assert payload["technician_id"] == 1
    assert payload["standard_id"] == 1
    assert run(db, "job", "list", "--status", "bogus", "--json") == 2
    assert cli_json_error(capsys) == "validation_error"
    assert run(db, "job", "show", "1") == 0
    assert "code: JOB-1" in capsys.readouterr().out


def test_show_commands(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    for group, code in (("technician", "T01"), ("standard", "STD-1"), ("instrument", "CAL-1")):
        assert run(db, group, "show", "1") == 0
        assert f"code: {code}" in capsys.readouterr().out
    assert run(db, "instrument", "retire", "1", "--actor", "alice") == 0
    assert "status: retired" in capsys.readouterr().out
    assert cli_exit(db, capsys, "customer", "deactivate", "1", "--actor", "alice") == 0
    assert run(db, "customer", "activate", "1", "--actor", "alice") == 0
    assert "active: yes" in capsys.readouterr().out
