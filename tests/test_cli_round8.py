"""CLI leaves for signing, PT management and instrument risk."""

from pathlib import Path

import pytest

from helpers import command_json, issue_certificate_cli, quiet, run_cli
from test_cli_certificates import complete_job
from truemark.certificate_signing import KEY_ENV


def test_certificate_signing_cli(
    lab_db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_ENV, "cli-signing-key-0123456789")
    quiet(capsys, complete_job(lab_db))
    assert quiet(capsys, issue_certificate_cli(lab_db)) == 0
    signed = command_json(lab_db, capsys, "certificate sign 1 --actor alice --on 2026-12-12")
    assert signed["algorithm"] == "hmac-sha256"
    verdict = command_json(lab_db, capsys, "certificate signature 1")
    assert verdict["verdict"] == "verified"
    chain = command_json(lab_db, capsys, "certificate signature-chain 1")
    assert [row["verdict"] for row in chain] == ["verified"]
    summary = command_json(lab_db, capsys, "certificate signature-summary")
    assert summary["signed"] == 1
    assert summary["current_unsigned"] == 0


def test_certificate_signing_cli_refuses_without_key(
    lab_db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(KEY_ENV, raising=False)
    quiet(capsys, complete_job(lab_db))
    assert quiet(capsys, issue_certificate_cli(lab_db)) == 0
    code = run_cli(lab_db, "certificate", "sign", "1", "--actor", "alice", "--on", "2026-12-12")
    capsys.readouterr()
    assert code != 0
    verdict = command_json(lab_db, capsys, "certificate signature 1")
    assert verdict["verdict"] == "unsigned"


def test_pt_management_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    created = command_json(
        lab_db,
        capsys,
        "pt create --actor alice --code PT-1 --title Mass --measurand mass"
        " --unit g --assigned-value 100 --assigned-uncertainty 0.04 --sigma-pt 0.15",
    )
    round_id = str(created["id"])
    assert run_cli(lab_db, "pt", "open", round_id, "--actor", "alice", "--on", "2026-11-01") == 0
    capsys.readouterr()
    enrolled = command_json(
        lab_db,
        capsys,
        f"pt enroll {round_id} --actor alice --participant LAB-A --deadline 2026-12-01",
    )
    participant_id = str(enrolled["id"])
    assert enrolled["circulation_position"] == 1
    dispatched = command_json(
        lab_db, capsys, f"pt dispatch {participant_id} --actor alice --on 2026-11-03"
    )
    assert dispatched["status"] == "dispatched"
    participants = command_json(lab_db, capsys, f"pt participants {round_id}")
    assert participants[0]["participant_code"] == "LAB-A"
    summary = command_json(lab_db, capsys, f"pt management-summary {round_id} --as-of 2026-12-10")
    assert summary["sample_with"] == "LAB-A"
    assert summary["overdue"] == 1
    overdue = command_json(lab_db, capsys, "pt overdue --as-of 2026-12-10")
    assert [row["participant_code"] for row in overdue] == ["LAB-A"]


def test_instrument_risk_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assessed = command_json(
        lab_db,
        capsys,
        "instrument criticality 1 --actor alice --on 2026-12-01"
        " --criticality-class critical --rationale 'line stops'",
    )
    assert assessed["criticality_class"] == "critical"
    assert assessed["review_due_on"] == "2027-06-01"
    risk = command_json(lab_db, capsys, "instrument risk 1 --as-of 2026-12-15")
    assert risk["criticality_class"] == "critical"
    assert risk["score"] >= 40
    queue = command_json(lab_db, capsys, "instrument review-queue --as-of 2026-12-15")
    assert queue[0]["instrument_id"] == 1
    due = command_json(lab_db, capsys, "instrument reviews-due --as-of 2027-07-01")
    assert [row["instrument_id"] for row in due] == [1]
