"""PT CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_pt_round_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    create = [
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
        "--json",
    ]
    assert run_cli(db, *create) == 0
    assert captured_json(capsys)["status"] == "draft"
    assert run_cli(db, "pt", "open", "1", "--actor", "alice", "--on", "2026-11-01", "--json") == 0
    assert captured_json(capsys)["status"] == "open"
    record = [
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
        "--json",
    ]
    assert run_cli(db, *record) == 0
    result_id = captured_json(capsys)["id"]
    assert run_cli(db, "pt", "scored", "1", "--json") == 0
    scored = captured_json(capsys)
    assert scored[0]["verdict"] == "unsatisfactory"
    assert run_cli(db, "pt", "summary", "1", "--json") == 0
    summary = captured_json(capsys)
    assert summary["unsatisfactory"] == 1 and summary["corrective_actions_open"] == 1
    assert (
        run_cli(
            db,
            "pt",
            "corrective",
            str(result_id),
            "--actor",
            "alice",
            "--action",
            "Retrain and recalibrate",
            "--json",
        )
        == 0
    )
    assert "Retrain" in captured_json(capsys)["corrective_action"]
    assert run_cli(db, "pt", "own-history", "--json") == 0
    assert captured_json(capsys)[0]["round_code"] == "PT-1"
    assert run_cli(db, "pt", "history", "--participant", "OWN", "--json") == 0
    assert len(captured_json(capsys)) == 1
    assert run_cli(db, "pt", "close", "1", "--actor", "alice", "--on", "2026-12-01", "--json") == 0
    assert captured_json(capsys)["status"] == "closed"
    # Recording into a closed round is refused with exit 1.
    assert run_cli(db, *record[:-1]) == 1
    drain(capsys)
