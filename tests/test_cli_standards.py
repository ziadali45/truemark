import json
from pathlib import Path

import pytest

from helpers import create_standard_cli
from helpers import run_cli as run


def test_standard_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(db, "init")
    capsys.readouterr()
    created = create_standard_cli(
        db,
        name="Gauge block set",
        serial="GB-100",
        traceability="NMI-2026-441",
        extra=("--json",),
    )
    assert created == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["traceability_ref"] == "NMI-2026-441"
    assert payload["expires_on"] == "2027-06-30"
    assert payload["uncertainty"] == "0.002"
    assert run(db, "standard", "list", "--expiring-before", "2027-01-01") == 0
    assert capsys.readouterr().out.strip() == "(none)"
    assert run(db, "standard", "retire", "1", "--actor", "alice") == 0
    assert "active: no" in capsys.readouterr().out


def test_standard_bad_dates_exit_2(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(db, "init")
    capsys.readouterr()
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
    assert json.loads(capsys.readouterr().out)["error"] == "validation_error"
