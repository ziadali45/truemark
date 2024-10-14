import json
from pathlib import Path

import pytest

from helpers import run_cli as run
from test_cli_certificates import complete_job


def test_invoice_create_and_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    complete_job(db)
    capsys.readouterr()
    assert (
        run(
            db,
            "invoice",
            "create",
            "--actor",
            "alice",
            "--customer",
            "1",
            "--number",
            "INV-1",
            "--jobs",
            "1",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_cents"] == 15000
    assert payload["total"] == "150.00"
    assert payload["status"] == "draft"
    assert run(db, "invoice", "list", "--status", "draft") == 0
    assert "INV-1" in capsys.readouterr().out
    assert run(db, "invoice", "show", "1") == 0
    assert "total: 150.00" in capsys.readouterr().out


def test_invoice_transition_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    complete_job(db)
    run(
        db,
        "invoice",
        "create",
        "--actor",
        "alice",
        "--customer",
        "1",
        "--number",
        "INV-1",
        "--jobs",
        "1",
    )
    capsys.readouterr()
    assert run(db, "invoice", "transition", "1", "--actor", "alice", "--to", "paid", "--json") == 1
    assert json.loads(capsys.readouterr().out)["error"] == "invalid_transition"
    assert (
        run(
            db,
            "invoice",
            "transition",
            "1",
            "--actor",
            "alice",
            "--to",
            "issued",
            "--on",
            "2026-12-12",
        )
        == 0
    )
    assert "status: issued" in capsys.readouterr().out
    assert run(db, "invoice", "transition", "1", "--actor", "alice", "--to", "paid") == 0
    assert "status: paid" in capsys.readouterr().out
