from pathlib import Path

import pytest

from helpers import captured_json, create_invoice_cli
from helpers import run_cli as run
from test_cli_certificates import complete_job


def test_invoice_create_and_list(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    capsys.readouterr()
    assert create_invoice_cli(db, extra=("--json",)) == 0
    payload = captured_json(capsys)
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
    capsys.readouterr()
    assert run(db, "invoice", "transition", "1", "--actor", "alice", "--to", "paid", "--json") == 1
    assert captured_json(capsys)["error"] == "invalid_transition"
    assert (
        run(
            db,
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
        == 0
    )
    assert "status: issued" in capsys.readouterr().out
    assert run(db, "invoice", "transition", "1", "--actor", "alice", "--to", "paid") == 0
    assert "status: paid" in capsys.readouterr().out


def test_invoice_payments_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = lab_db
    complete_job(db)
    create_invoice_cli(db)
    run(
        db, "invoice", "transition", "1", "--actor", "alice", "--to", "issued", "--on", "2026-12-12"
    )
    capsys.readouterr()
    pay = ("invoice", "pay", "1", "--actor", "alice", "--method", "bank_transfer")
    assert run(db, *pay, "--amount", "50.00", "--on", "2026-12-15", "--json") == 0
    assert captured_json(capsys)["amount_cents"] == 5000
    assert run(db, "invoice", "balance", "1", "--json") == 0
    balance = captured_json(capsys)
    assert (balance["paid_cents"], balance["balance_cents"]) == (5000, 10000)
    credit = (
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
        "--json",
    )
    assert run(db, *credit) == 0
    assert captured_json(capsys)["code"] == "CN-1"
    assert run(db, "invoice", "show", "1", "--json") == 0
    assert captured_json(capsys)["status"] == "paid"
    assert run(db, "invoice", "payments", "1") == 0
    assert "bank_transfer" in capsys.readouterr().out
    assert run(db, "invoice", "credit-notes", "1") == 0
    assert "CN-1" in capsys.readouterr().out
    assert run(db, *pay, "--amount", "1.00", "--on", "2026-12-17", "--json") == 2
    assert captured_json(capsys)["error"] == "validation_error"
