import json
from pathlib import Path

import pytest

from helpers import add_point_cli, create_job_cli, issue_certificate_cli, record_cli
from helpers import run_cli as run
from helpers import seed_lab_cli as seed_lab


def complete_job(db: Path) -> None:
    seed_lab(db)
    create_job_cli(db, price="150.00")
    add_point_cli(db)
    record_cli(db, "as_found", "10.9")
    record_cli(db, "as_left", "10.1")
    for target in ("scheduled", "in_progress", "awaiting_review"):
        run(db, "job", "transition", "1", "--actor", "alice", "--to", target)
    run(db, "job", "transition", "1", "--actor", "alice", "--to", "completed", "--on", "2026-12-10")


def test_issue_certificate_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    complete_job(db)
    capsys.readouterr()
    assert issue_certificate_cli(db, extra=("--json",)) == 0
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
    issue_certificate_cli(db)
    capsys.readouterr()
    assert run(db, "certificate", "list") == 0
    assert "CERT-1" in capsys.readouterr().out
