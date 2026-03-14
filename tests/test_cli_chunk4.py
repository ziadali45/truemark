"""CLI leaves for transfer pricing, uncertainty studies, backup drills."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json

Capsys = pytest.CaptureFixture[str]


def test_transfer_pricing_cli_flow(lab_db: Path, capsys: Capsys) -> None:
    for code, name in (("CAI-1", "Cairo"), ("ALX-1", "Alexandria")):
        argv = ("branch", "create", "--actor", "alice", "--code", code, "--name", name)
        assert cli_exit(lab_db, capsys, *argv) == 0
    rule_argv = (
        "branch",
        "tp-rule-create",
        "--actor",
        "alice",
        "--code",
        "TP-1",
        "--from-branch",
        "1",
        "--to-branch",
        "2",
        "--kind",
        "calibration",
        "--markup-bps",
        "1000",
        "--fee",
        "5.00",
        "--on",
        "2026-01-01",
    )
    rule = cli_json(lab_db, capsys, *rule_argv)
    assert rule["markup_bps"] == 1000 and rule["fixed_fee_cents"] == 500
    charge_argv = (
        "branch",
        "tp-charge",
        "--actor",
        "alice",
        "--code",
        "TC-1",
        "--from-branch",
        "1",
        "--to-branch",
        "2",
        "--kind",
        "calibration",
        "--base",
        "200.00",
        "--on",
        "2026-03-01",
    )
    charge = cli_json(lab_db, capsys, *charge_argv)
    assert charge["total_cents"] == 22500
    assert cli_json(lab_db, capsys, "branch", "tp-rules")[0]["code"] == "TP-1"
    assert cli_json(lab_db, capsys, "branch", "tp-charges")[0]["status"] == "issued"
    period = ("--starts-on", "2026-03-01", "--ends-on", "2026-03-31")
    settlement = cli_json(lab_db, capsys, "branch", "tp-settlement", *period)
    assert settlement[0]["outstanding_cents"] == 22500
    nets = cli_json(lab_db, capsys, "branch", "tp-nets", *period)
    assert nets[0]["net_payer_code"] == "ALX-1"
    settle_argv = ("branch", "tp-settle", "1", "--actor", "bob", "--on", "2026-03-15")
    assert cli_json(lab_db, capsys, *settle_argv)["status"] == "settled"
    retire_argv = ("branch", "tp-rule-deactivate", "1", "--actor", "alice")
    assert cli_json(lab_db, capsys, *retire_argv)["active"] is False
