from pathlib import Path

import pytest

from helpers import cli_json, create_job_cli, drain
from helpers import run_cli as run


def open_nc(db: Path, capsys: pytest.CaptureFixture[str], severity: str, text: str) -> dict:
    create_job_cli(db, assigned=False)
    drain(capsys)
    return cli_json(
        db,
        capsys,
        "nonconformance",
        "open",
        "--actor",
        "alice",
        "--job",
        "1",
        "--code",
        "NC-1",
        "--severity",
        severity,
        "--description",
        text,
        "--opened-on",
        "2026-12-03",
    )


def test_open_and_list_nonconformance(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    payload = open_nc(lab_db, capsys, "major", "Fixture slipped")
    assert payload["status"] == "open"
    assert payload["severity"] == "major"
    assert run(lab_db, "nonconformance", "list", "--open-only") == 0
    assert "NC-1" in capsys.readouterr().out


def test_close_nonconformance(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    open_nc(lab_db, capsys, "minor", "Label smudged")
    payload = cli_json(
        lab_db,
        capsys,
        "nonconformance",
        "close",
        "1",
        "--actor",
        "bob",
        "--resolution",
        "Relabelled and verified",
        "--closed-on",
        "2026-12-04",
    )
    assert payload["status"] == "closed"
    assert payload["closed_by"] == "bob"
