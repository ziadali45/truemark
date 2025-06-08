from pathlib import Path

import pytest

from helpers import cli_json, create_standard_cli, drain
from helpers import run_cli as run
from test_cli_billing import cli_json_error


def test_standard_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(db, "init")
    drain(capsys)
    created = create_standard_cli(
        db, name="Gauge block set", serial="GB-100", traceability="NMI-2026-441"
    )
    assert created == 0
    drain(capsys)
    payload = cli_json(db, capsys, "standard", "show", "1")
    assert payload["traceability_ref"] == "NMI-2026-441"
    assert payload["expires_on"] == "2027-06-30"
    assert payload["uncertainty"] == "0.002"
    assert run(db, "standard", "list", "--expiring-before", "2027-01-01") == 0
    assert capsys.readouterr().out.strip() == "(none)"
    assert run(db, "standard", "retire", "1", "--actor", "alice") == 0
    assert "active: no" in capsys.readouterr().out


def test_standard_bad_dates_exit_2(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(db, "init")
    drain(capsys)
    code = create_standard_cli(
        db,
        name="X",
        serial="S",
        traceability="T",
        calibrated_on="2027-01-01",
        expires_on="2026-01-01",
        uncertainty="0.1",
        extra=("--json",),
    )
    assert code == 2
    assert cli_json_error(capsys) == "validation_error"
