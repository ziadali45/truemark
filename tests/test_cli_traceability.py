"""CLI traceability chain and recall commands."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_standard_cli, drain, run_cli


def test_chain_and_finding_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_cli(db, "init")
    create_standard_cli(db)
    drain(capsys)
    cli_json(
        db,
        capsys,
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
    assert (
        cli_exit(db, capsys, "standard", "set-parent", "2", "--actor", "alice", "--parent", "1")
        == 0
    )
    links = cli_json(db, capsys, "standard", "chain", "2")
    assert [link["code"] for link in links] == ["STD-2", "STD-1"]
    assert links[-1]["is_root"] is True
    finding = cli_json(
        db,
        capsys,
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
    )
    assert finding["status"] == "open"
    impact = cli_json(db, capsys, "standard", "impact", "1")
    assert impact["standard_code"] == "STD-1"
    assert impact["certificates"] == []
    assert run_cli(db, "standard", "raise-recall", "1", "--actor", "alice") == 0
    assert "created 0" in capsys.readouterr().out
    findings = cli_json(db, capsys, "standard", "findings", "--open-only")
    assert [item["code"] for item in findings] == ["FIND-1"]
    closed = run_cli(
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
    assert closed == 0
    drain(capsys)
    assert cli_exit(db, capsys, "standard", "set-parent", "2", "--actor", "alice", "--clear") == 0
    assert len(cli_json(db, capsys, "standard", "chain", "2")) == 1
