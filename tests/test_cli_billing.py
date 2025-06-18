from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_invoice_cli, drain
from helpers import run_cli as run
from test_cli_certificates import complete_job


def issued_invoice(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    complete_job(db)
    create_invoice_cli(db)
    cli_exit(
        db,
        capsys,
        "invoice",
        "transition",
        "1",
        "--actor",
        "alice",
        "--to",
        "issued",
        "--on",
        "2026-12-12",
    )


def test_invoice_create_and_list(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    drain(capsys)
    assert create_invoice_cli(db) == 0
    drain(capsys)
    payload = cli_json(db, capsys, "invoice", "show", "1")
    assert payload["total_cents"] == 15000
    assert payload["total"] == "150.00"
    assert payload["status"] == "draft"
    assert run(db, "invoice", "list", "--status", "draft") == 0
    assert "INV-1" in capsys.readouterr().out
    assert run(db, "invoice", "show", "1") == 0
    assert "total: 150.00" in capsys.readouterr().out


def test_invoice_transition_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    create_invoice_cli(db)
    drain(capsys)
    assert run(db, "invoice", "transition", "1", "--actor", "alice", "--to", "paid", "--json") == 1
    assert cli_json_error(capsys) == "invalid_transition"
    issued = cli_json(
        db,
        capsys,
        "invoice",
        "transition",
        "1",
        "--actor",
        "alice",
        "--to",
        "issued",
        "--on",
        "2026-12-12",
    )
    assert issued["status"] == "issued"
    paid = cli_json(db, capsys, "invoice", "transition", "1", "--actor", "alice", "--to", "paid")
    assert paid["status"] == "paid"


def cli_json_error(capsys: pytest.CaptureFixture[str]) -> str:
    import json

    return str(json.loads(capsys.readouterr().out)["error"])


def test_invoice_payments_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    issued_invoice(db, capsys)
    pay = ("invoice", "pay", "1", "--actor", "alice", "--method", "bank_transfer")
    payment = cli_json(db, capsys, *pay, "--amount", "50.00", "--on", "2026-12-15")
    assert payment["amount_cents"] == 5000
    balance = cli_json(db, capsys, "invoice", "balance", "1")
    assert (balance["paid_cents"], balance["balance_cents"]) == (5000, 10000)
    credit = cli_json(
        db,
        capsys,
        "invoice",
        "credit-note",
        "1",
        "--actor",
        "alice",
        "--code",
        "CN-1",
        "--amount",
        "100.00",
        "--reason",
        "goodwill",
        "--on",
        "2026-12-16",
    )
    assert credit["code"] == "CN-1"
    assert cli_json(db, capsys, "invoice", "show", "1")["status"] == "paid"
    assert run(db, "invoice", "payments", "1") == 0
    assert "bank_transfer" in capsys.readouterr().out
    assert run(db, "invoice", "credit-notes", "1") == 0
    assert "CN-1" in capsys.readouterr().out
    assert run(db, *pay, "--amount", "1.00", "--on", "2026-12-17", "--json") == 2
    assert cli_json_error(capsys) == "validation_error"
