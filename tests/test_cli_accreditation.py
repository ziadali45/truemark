"""Scope commands through the CLI."""

from pathlib import Path

import pytest

from helpers import cli_json


def test_scope_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    scope = cli_json(
        lab_db,
        capsys,
        "scope",
        "create",
        "--actor",
        "alice",
        "--code",
        "SCOPE-LEN",
        "--parameter",
        "length",
        "--range-low",
        "0",
        "--range-high",
        "300",
        "--unit",
        "mm",
        "--cmc",
        "0.01",
        "--valid-from",
        "2026-01-01",
    )
    assert scope["status"] == "active"
    check = cli_json(
        lab_db,
        capsys,
        "scope",
        "check",
        "--parameter",
        "length",
        "--value",
        "150",
        "--unit",
        "mm",
        "--uncertainty",
        "0.02",
        "--as-of",
        "2026-12-25",
    )
    assert check["accredited"] is True
    rows = cli_json(lab_db, capsys, "scope", "list", "--parameter", "length")
    assert [row["code"] for row in rows] == ["SCOPE-LEN"]
