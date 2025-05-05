"""SLA credit commands through the CLI."""

from pathlib import Path

import pytest

from helpers import cli_json, create_contract_cli, drain


def test_sla_credit_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert create_contract_cli(lab_db) == 0
    drain(capsys)
    terms = cli_json(
        lab_db,
        capsys,
        "sla",
        "terms",
        "--actor",
        "alice",
        "--contract",
        "1",
        "--turnaround-days",
        "5",
        "--per-day-pct",
        "2",
        "--cap-pct",
        "10",
        "--on",
        "2026-01-02",
    )
    assert terms["turnaround_days"] == 5
    credit = cli_json(
        lab_db,
        capsys,
        "sla",
        "assess-credit",
        "--actor",
        "alice",
        "--code",
        "CR-1",
        "--contract",
        "1",
        "--since",
        "2026-12-01",
        "--until",
        "2026-12-31",
        "--period-value",
        "1000.00",
        "--on",
        "2027-01-05",
    )
    assert credit["credit_cents"] == 0
    balance = cli_json(lab_db, capsys, "sla", "credit-balance", "1")
    assert balance["outstanding_cents"] == 0
