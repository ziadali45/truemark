"""Payment-plan CLI leaves through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json, run_command
from test_cli_billing import issued_invoice

CREATE = (
    "payment-plan create --actor alice --invoice 1 --code PP-CLI"
    " --installments 3 --first-due-on 2027-01-15 --on 2026-12-20"
)


def test_payment_plan_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    issued_invoice(lab_db, capsys)
    created = command_json(lab_db, capsys, CREATE)
    assert created["code"] == "PP-CLI" and created["status"] == "active"
    rows = cli_json(lab_db, capsys, "payment-plan", "installments", "1")
    assert [row["amount_cents"] for row in rows] == [5000, 5000, 5000]
    early, _out = run_command(
        lab_db,
        capsys,
        "payment-plan pay 1 --actor alice --position 2 --method card --on 2027-01-15",
    )
    assert early == 1
    paid = command_json(
        lab_db,
        capsys,
        "payment-plan pay 1 --actor alice --position 1 --method card --on 2027-01-15",
    )
    assert paid["status"] == "paid" and paid["payment_id"] == 1
    progress = cli_json(lab_db, capsys, "payment-plan", "progress", "1")
    assert progress["paid_pct"] == 33 and progress["pending_cents"] == 10000
    moved = command_json(
        lab_db,
        capsys,
        "payment-plan reschedule 1 --actor alice --position 2"
        " --due-on 2027-03-01 --reason shutdown",
    )
    assert moved["due_on"] == "2027-03-01"
    shown = cli_json(lab_db, capsys, "payment-plan", "show", "1")
    assert shown["invoice_id"] == 1
    listed = cli_json(lab_db, capsys, "payment-plan", "list", "--status", "active")
    assert [row["code"] for row in listed] == ["PP-CLI"]


def test_payment_plan_register_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    issued_invoice(lab_db, capsys)
    command_json(lab_db, capsys, CREATE)
    overdue = cli_json(lab_db, capsys, "payment-plan", "overdue", "--as-of", "2027-01-20")
    assert [(row["position"], row["days_overdue"]) for row in overdue] == [(1, 5)]
    summary = cli_json(lab_db, capsys, "payment-plan", "summary", "--as-of", "2027-01-20")
    assert summary["pending_cents"] == 15000 and summary["overdue_cents"] == 5000
    cancelled = command_json(
        lab_db,
        capsys,
        "payment-plan cancel 1 --actor alice --on 2027-01-21 --reason renegotiated",
    )
    assert cancelled["status"] == "cancelled"
    assert cli_json(lab_db, capsys, "payment-plan", "overdue", "--as-of", "2027-02-01") == []
