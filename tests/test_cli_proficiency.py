"""PT CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json

RECORD = [
    "pt",
    "record",
    "--actor",
    "alice",
    "--round",
    "1",
    "--participant",
    "OWN",
    "--value",
    "100.6",
    "--uncertainty",
    "0.03",
    "--reported-on",
    "2026-11-20",
    "--own-lab",
]


def test_pt_round_flow_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    created = cli_json(
        lab_db,
        capsys,
        "pt",
        "create",
        "--actor",
        "alice",
        "--code",
        "PT-1",
        "--title",
        "Mass",
        "--measurand",
        "mass",
        "--unit",
        "g",
        "--assigned-value",
        "100",
        "--assigned-uncertainty",
        "0.04",
        "--sigma-pt",
        "0.15",
    )
    assert created["status"] == "draft"
    opened = cli_json(lab_db, capsys, "pt", "open", "1", "--actor", "alice", "--on", "2026-11-01")
    assert opened["status"] == "open"
    result_id = cli_json(lab_db, capsys, *RECORD)["id"]
    scored = cli_json(lab_db, capsys, "pt", "scored", "1")
    assert scored[0]["verdict"] == "unsatisfactory"
    summary = cli_json(lab_db, capsys, "pt", "summary", "1")
    assert summary["unsatisfactory"] == 1 and summary["corrective_actions_open"] == 1
    corrected = cli_json(
        lab_db,
        capsys,
        "pt",
        "corrective",
        str(result_id),
        "--actor",
        "alice",
        "--action",
        "Retrain and recalibrate",
    )
    assert "Retrain" in corrected["corrective_action"]
    assert cli_json(lab_db, capsys, "pt", "own-history")[0]["round_code"] == "PT-1"
    assert len(cli_json(lab_db, capsys, "pt", "history", "--participant", "OWN")) == 1
    closed = cli_json(lab_db, capsys, "pt", "close", "1", "--actor", "alice", "--on", "2026-12-01")
    assert closed["status"] == "closed"
    # Recording into a closed round is refused with exit 1.
    assert cli_exit(lab_db, capsys, *RECORD) == 1
