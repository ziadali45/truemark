import json
from pathlib import Path

import pytest

from test_cli_customers import run
from test_cli_jobs import seed_lab


def test_open_and_list_nonconformance(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
            "nonconformance",
            "open",
            "--actor",
            "alice",
            "--job",
            "1",
            "--code",
            "NC-1",
            "--severity",
            "major",
            "--description",
            "Fixture slipped",
            "--opened-on",
            "2026-12-03",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "open"
    assert payload["severity"] == "major"
    assert run(db, "nonconformance", "list", "--open-only") == 0
    assert "NC-1" in capsys.readouterr().out


def test_close_nonconformance(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
    run(
        db,
        "nonconformance",
        "open",
        "--actor",
        "alice",
        "--job",
        "1",
        "--code",
        "NC-1",
        "--severity",
        "minor",
        "--description",
        "Label smudged",
        "--opened-on",
        "2026-12-03",
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "nonconformance",
            "close",
            "1",
            "--actor",
            "bob",
            "--resolution",
            "Relabelled and verified",
            "--closed-on",
            "2026-12-04",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "closed"
    assert payload["closed_by"] == "bob"
