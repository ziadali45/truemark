import json
from pathlib import Path

import pytest

from test_cli_customers import run


def test_standard_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    run(db, "init")
    capsys.readouterr()
    assert (
        run(
            db,
            "standard",
            "create",
            "--actor",
            "alice",
            "--code",
            "STD-1",
            "--name",
            "Gauge block set",
            "--serial",
            "GB-100",
            "--traceability",
            "NMI-2026-441",
            "--calibrated-on",
            "2026-07-01",
            "--expires-on",
            "2027-06-30",
            "--uncertainty",
            "0.002",
            "--unit",
            "mm",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["traceability_ref"] == "NMI-2026-441"
    assert payload["expires_on"] == "2027-06-30"
    assert payload["uncertainty"] == "0.002"
    assert run(db, "standard", "list", "--expiring-before", "2027-01-01") == 0
    assert capsys.readouterr().out.strip() == "(none)"
    assert run(db, "standard", "retire", "1", "--actor", "alice") == 0
    assert "active: False" in capsys.readouterr().out


def test_standard_bad_dates_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    run(db, "init")
    capsys.readouterr()
    code = run(
        db,
        "standard",
        "create",
        "--actor",
        "alice",
        "--code",
        "STD-1",
        "--name",
        "X",
        "--serial",
        "S",
        "--traceability",
        "T",
        "--calibrated-on",
        "2027-01-01",
        "--expires-on",
        "2026-01-01",
        "--uncertainty",
        "0.1",
        "--unit",
        "mm",
        "--json",
    )
    assert code == 2
    assert json.loads(capsys.readouterr().out)["error"] == "validation_error"
