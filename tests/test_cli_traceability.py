"""CLI traceability chain and recall commands."""

from pathlib import Path

import pytest

from helpers import captured_json, create_standard_cli, run_cli


def test_chain_and_finding_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_cli(db, "init")
    create_standard_cli(db)
    run_cli(
        db,
        "standard",
        "create",
        "--actor",
        "alice",
        "--code",
        "STD-2",
        "--name",
        "Working blocks",
        "--serial",
        "GB-2",
        "--traceability",
        "LAB-2026-9",
        "--calibrated-on",
        "2026-08-01",
        "--expires-on",
        "2027-08-01",
        "--uncertainty",
        "0.004",
        "--unit",
        "mm",
    )
    capsys.readouterr()
    assert run_cli(db, "standard", "set-parent", "2", "--actor", "alice", "--parent", "1") == 0
    capsys.readouterr()
    assert run_cli(db, "standard", "chain", "2", "--json") == 0
    links = captured_json(capsys)
    assert [link["code"] for link in links] == ["STD-2", "STD-1"]
    assert links[-1]["is_root"] is True
    assert (
        run_cli(
            db,
            "standard",
            "finding",
            "--actor",
            "alice",
            "--code",
            "FIND-1",
            "--standard",
            "1",
            "--found-on",
            "2026-12-20",
            "--deviation",
            "0.021",
            "--description",
            "Reads high",
            "--json",
        )
        == 0
    )
    assert captured_json(capsys)["status"] == "open"
    assert run_cli(db, "standard", "impact", "1", "--json") == 0
    impact = captured_json(capsys)
    assert impact["standard_code"] == "STD-1"
    assert impact["certificates"] == []
    assert run_cli(db, "standard", "raise-recall", "1", "--actor", "alice") == 0
    assert "created 0" in capsys.readouterr().out
    assert run_cli(db, "standard", "findings", "--open-only", "--json") == 0
    assert [item["code"] for item in captured_json(capsys)] == ["FIND-1"]
    assert (
        run_cli(
            db,
            "standard",
            "close-finding",
            "1",
            "--actor",
            "alice",
            "--resolution",
            "No affected work",
            "--closed-on",
            "2026-12-22",
        )
        == 0
    )
    capsys.readouterr()
    assert run_cli(db, "standard", "set-parent", "2", "--actor", "alice", "--clear") == 0
    capsys.readouterr()
    assert run_cli(db, "standard", "chain", "2", "--json") == 0
    assert len(captured_json(capsys)) == 1
