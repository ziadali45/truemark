import json
from pathlib import Path

import pytest

from helpers import create_job_cli
from helpers import run_cli as run
from helpers import seed_lab_cli as seed_lab


def complete_job(db: Path) -> None:
    seed_lab(db)
    create_job_cli(db, price="150.00")
    run(
        db,
        "measurement",
        "add",
        "--actor",
        "alice",
        "--job",
        "1",
        "--label",
        "P1",
        "--nominal",
        "10",
        "--unit",
        "mm",
        "--tolerance-plus",
        "0.5",
        "--tolerance-minus",
        "0.5",
        "--uncertainty",
        "0.1",
    )
    run(
        db,
        "measurement",
        "record",
        "1",
        "--actor",
        "alice",
        "--phase",
        "as_found",
        "--value",
        "10.9",
    )
    run(
        db,
        "measurement",
        "record",
        "1",
        "--actor",
        "alice",
        "--phase",
        "as_left",
        "--value",
        "10.1",
    )
    for target in ("scheduled", "in_progress", "awaiting_review"):
        run(db, "job", "transition", "1", "--actor", "alice", "--to", target)
    run(db, "job", "transition", "1", "--actor", "alice", "--to", "completed", "--on", "2026-12-10")


def test_issue_certificate_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    complete_job(db)
    capsys.readouterr()
    assert (
        run(
            db,
            "certificate",
            "issue",
            "--actor",
            "alice",
            "--job",
            "1",
            "--number",
            "CERT-1",
            "--issued-on",
            "2026-12-11",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["result"] == "pass"
    assert payload["next_due_on"] == "2027-12-10"


def test_check_and_list_certificates(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    complete_job(db)
    capsys.readouterr()
    assert run(db, "certificate", "check", "--job", "1", "--issued-on", "2026-12-11", "--json") == 0
    assert json.loads(capsys.readouterr().out) == {
        "issuable": True,
        "job_id": 1,
        "result": "pass",
    }
    run(
        db,
        "certificate",
        "issue",
        "--actor",
        "alice",
        "--job",
        "1",
        "--number",
        "CERT-1",
        "--issued-on",
        "2026-12-11",
    )
    capsys.readouterr()
    assert run(db, "certificate", "list") == 0
    assert "CERT-1" in capsys.readouterr().out
