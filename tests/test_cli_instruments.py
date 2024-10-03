import json
from pathlib import Path

import pytest

from test_cli_customers import run


def test_instrument_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    run(db, "init")
    run(db, "customer", "create", "--actor", "alice", "--code", "ACME", "--name", "Acme")
    capsys.readouterr()
    assert (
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
            "Digital caliper",
            "--serial",
            "SN-1",
            "--interval-months",
            "12",
            "--last-calibrated-on",
            "2026-01-31",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["next_due_on"] == "2027-01-31"
    assert payload["status"] == "active"
    assert run(db, "instrument", "list", "--customer", "1") == 0
    assert "CAL-1" in capsys.readouterr().out
    assert run(db, "instrument", "show", "99", "--json") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "not_found"
