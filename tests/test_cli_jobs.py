import json
from pathlib import Path

import pytest

from helpers import create_job_cli
from helpers import run_cli as run
from helpers import seed_lab_cli as seed_lab


def test_job_flow_with_dollar_price(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    seed_lab(db)
    capsys.readouterr()
    assert (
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
            "--technician",
            "1",
            "--standard",
            "1",
            "--price",
            "150.50",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["price_cents"] == 15050
    assert payload["status"] == "received"
    assert run(db, "job", "transition", "1", "--actor", "alice", "--to", "scheduled") == 0
    assert "status: scheduled" in capsys.readouterr().out
    assert run(db, "job", "list", "--status", "scheduled") == 0
    assert "JOB-1" in capsys.readouterr().out


def test_job_fractional_cents_and_bad_transition(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "lab.db"
    seed_lab(db)
    capsys.readouterr()
    assert (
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
            "--price",
            "10.005",
            "--json",
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out)["error"] == "validation_error"
    create_job_cli(db, assigned=False)
    capsys.readouterr()
    assert run(db, "job", "transition", "1", "--actor", "alice", "--to", "completed", "--json") == 1
    assert json.loads(capsys.readouterr().out)["error"] == "invalid_transition"
