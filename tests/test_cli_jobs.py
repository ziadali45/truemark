import json
from pathlib import Path

import pytest

from test_cli_customers import run


def seed_lab(db: Path) -> None:
    run(db, "init")
    run(db, "customer", "create", "--actor", "alice", "--code", "ACME", "--name", "Acme")
    run(
        db,
        "technician",
        "create",
        "--actor",
        "alice",
        "--code",
        "T01",
        "--name",
        "Sam Rivera",
        "--level",
        "3",
    )
    run(
        db,
        "standard",
        "create",
        "--actor",
        "alice",
        "--code",
        "STD-1",
        "--name",
        "Gauge blocks",
        "--serial",
        "GB-1",
        "--traceability",
        "NMI-1",
        "--calibrated-on",
        "2026-07-01",
        "--expires-on",
        "2027-06-30",
        "--uncertainty",
        "0.002",
        "--unit",
        "mm",
    )
    run(
        db,
        "instrument",
        "create",
        "--actor",
        "alice",
        "--customer",
        "1",
        "--code",
        "CAL-1",
        "--description",
        "Caliper",
        "--serial",
        "SN-1",
        "--interval-months",
        "12",
    )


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
    assert run(db, "job", "transition", "1", "--actor", "alice", "--to", "completed", "--json") == 1
    assert json.loads(capsys.readouterr().out)["error"] == "invalid_transition"
