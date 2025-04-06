"""Subcontract CLI flow."""

from pathlib import Path

import pytest

from helpers import captured_json, create_job_cli, drain, run_cli, seed_lab_cli


def test_subcontract_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    assert create_job_cli(db) == 0
    drain(capsys)
    add_lab = [
        "subcontract",
        "add-lab",
        "--actor",
        "alice",
        "--code",
        "EXT-CLI",
        "--name",
        "External CLI Lab",
        "--json",
    ]
    assert run_cli(db, *add_lab) == 0
    assert captured_json(capsys)["code"] == "EXT-CLI"
    assert run_cli(db, "subcontract", "labs", "--json") == 0
    assert len(captured_json(capsys)) == 1
    send = [
        "subcontract",
        "send",
        "--actor",
        "alice",
        "--code",
        "SUB-CLI",
        "--job",
        "1",
        "--lab",
        "1",
        "--on",
        "2026-12-05",
        "--promised-on",
        "2026-12-12",
        "--json",
    ]
    assert run_cli(db, *send) == 0
    assert captured_json(capsys)["status"] == "sent"
    overdue = ["subcontract", "overdue", "--as-of", "2026-12-20", "--json"]
    assert run_cli(db, *overdue) == 0
    assert [row["code"] for row in captured_json(capsys)] == ["SUB-CLI"]
    returned = [
        "subcontract",
        "return",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-12-18",
        "--result",
        "pass",
        "--certificate-ref",
        "EXT-1",
        "--json",
    ]
    assert run_cli(db, *returned) == 0
    assert captured_json(capsys)["status"] == "returned"
    assert run_cli(db, "subcontract", "list", "--status", "returned", "--json") == 0
    assert len(captured_json(capsys)) == 1
