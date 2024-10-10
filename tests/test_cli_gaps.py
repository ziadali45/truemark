import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_cli_customers import run
from test_cli_jobs import seed_lab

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
    assert result.stdout.strip() == "truemark 0.1.0"


def test_job_assign_and_bad_status(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    seed_lab(db)
    run(
        db,
        "job",
        "create",
        "--actor",
        "alice",
        "--code",
        "JOB-1",
        "--instrument",
        "1",
        "--received-on",
        "2026-12-01",
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "job",
            "assign",
            "1",
            "--actor",
            "alice",
            "--technician",
            "1",
            "--standard",
            "1",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["technician_id"] == 1
    assert payload["standard_id"] == 1
    assert run(db, "job", "list", "--status", "bogus", "--json") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "validation_error"
    assert run(db, "job", "show", "1") == 0
    assert "code: JOB-1" in capsys.readouterr().out


def test_show_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    seed_lab(db)
    capsys.readouterr()
    assert run(db, "technician", "show", "1") == 0
    assert "code: T01" in capsys.readouterr().out
    assert run(db, "standard", "show", "1") == 0
    assert "code: STD-1" in capsys.readouterr().out
    assert run(db, "instrument", "show", "1") == 0
    assert "code: CAL-1" in capsys.readouterr().out
    assert run(db, "instrument", "retire", "1", "--actor", "alice") == 0
    assert "status: retired" in capsys.readouterr().out
    assert run(db, "customer", "deactivate", "1", "--actor", "alice") == 0
    capsys.readouterr()
    assert run(db, "customer", "activate", "1", "--actor", "alice") == 0
    assert "active: yes" in capsys.readouterr().out
