from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_instrument_cli, drain
from helpers import run_cli as run
from test_cli_billing import cli_json_error


def test_instrument_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    cli_exit(db, capsys, "init")
    cli_exit(
        db, capsys, "customer", "create", "--actor", "alice", "--code", "ACME", "--name", "Acme"
    )
    created = create_instrument_cli(db, extra=("--last-calibrated-on", "2026-01-31"))
    assert created == 0
    drain(capsys)
    payload = cli_json(db, capsys, "instrument", "show", "1")
    assert payload["next_due_on"] == "2027-01-31"
    assert payload["status"] == "active"
    assert run(db, "instrument", "list", "--customer", "1") == 0
    assert "CAL-1" in capsys.readouterr().out
    assert run(db, "instrument", "show", "99", "--json") == 2
    assert cli_json_error(capsys) == "not_found"
