from pathlib import Path

import pytest

from helpers import (
    add_point_cli,
    cli_exit,
    cli_json,
    create_job_cli,
    drain,
    issue_certificate_cli,
    record_cli,
)
from helpers import run_cli as run


def complete_job(db: Path) -> int:
    create_job_cli(db, price="150.00")
    add_point_cli(db)
    record_cli(db, "as_found", "10.9")
    record_cli(db, "as_left", "10.1")
    for target in ("scheduled", "in_progress", "awaiting_review"):
        run(db, "job", "transition", "1", "--actor", "alice", "--to", target)
    return run(
        db, "job", "transition", "1", "--actor", "alice", "--to", "completed", "--on", "2026-12-10"
    )


def test_issue_certificate_end_to_end(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    drain(capsys)
    assert issue_certificate_cli(db) == 0
    drain(capsys)
    payload = cli_json(db, capsys, "certificate", "show", "1")["certificate"]
    assert payload["result"] == "pass"
    assert payload["next_due_on"] == "2027-12-10"


def test_check_and_list_certificates(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    drain(capsys)
    checked = cli_json(
        db, capsys, "certificate", "check", "--job", "1", "--issued-on", "2026-12-11"
    )
    assert checked == {
        "decision_rule": "guard_band",
        "issuable": True,
        "job_id": 1,
        "result": "pass",
    }
    issue_certificate_cli(db)
    drain(capsys)
    assert run(db, "certificate", "list") == 0
    assert "CERT-1" in capsys.readouterr().out


def test_show_certificate_with_snapshot_fields(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = lab_db
    complete_job(db)
    drain(capsys)
    assert issue_certificate_cli(db, extra=("--coverage-factor", "3")) == 0
    drain(capsys)
    payload = cli_json(db, capsys, "certificate", "show", "1")
    assert payload["certificate"]["decision_rule"] == "guard_band"
    assert payload["certificate"]["combined_uncertainty"] is None
    assert payload["budget_components"] == []
    assert cli_exit(db, capsys, "certificate", "show", "999") == 2
