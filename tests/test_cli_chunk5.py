"""Chunk 5 CLI leaves and the consumable reorder report."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_json, command_json, run_cli
from test_credit import draft_invoice
from truemark import consumables as items
from truemark import consumables_report as report
from truemark import consumables_stock as stock
from truemark.billing import transition_invoice
from truemark.dunning_promises import record_promise
from truemark.errors import ValidationError
from truemark.payments import invoice_balance
from truemark.specs import InvoiceStatus
from truemark.store import Store

Capsys = pytest.CaptureFixture[str]


def test_reorder_report_flags_low_and_fast_moving(store: Store) -> None:
    wipe = items.create_item(
        store, actor=ACTOR, code="WIPE", name="Wipes", unit="pack", reorder_level=5
    )
    glove = items.create_item(
        store, actor=ACTOR, code="GLOVE", name="Gloves", unit="box", reorder_level=2
    )
    calm = items.create_item(
        store, actor=ACTOR, code="CALM", name="Labels", unit="roll", reorder_level=1
    )
    for item, received, issued in ((wipe, 20, 16), (glove, 30, 27), (calm, 50, 1)):
        stock.record_movement(
            store,
            actor=ACTOR,
            item_id=item.id,
            kind="receive",
            quantity=received,
            occurred_on="2026-12-01",
            unit_cost_cents=100,
        )
        stock.record_movement(
            store,
            actor=ACTOR,
            item_id=item.id,
            kind="issue",
            quantity=issued,
            occurred_on="2026-12-20",
        )
    rows = report.reorder_report(store, as_of="2026-12-31", window_days=30, lead_days=14)
    assert [row.code for row in rows] == ["GLOVE", "WIPE"]
    glove_row, wipe_row = rows
    assert glove_row.balance == 3 and glove_row.days_of_cover == 3.3
    assert glove_row.suggested_qty == 13 and glove_row.estimated_cost_cents == 1300
    assert wipe_row.balance == 4 and wipe_row.suggested_qty == 8
    with pytest.raises(ValidationError, match="window_days"):
        report.reorder_report(store, as_of="2026-12-31", window_days=0)
    with pytest.raises(ValidationError, match="lead_days"):
        report.reorder_report(store, as_of="2026-12-31", lead_days=-1)


def test_hold_and_consumable_cli(db: Path, capsys: Capsys) -> None:
    assert run_cli(db, "init") == 0
    capsys.readouterr()
    run = lambda command: command_json(db, capsys, command)  # noqa: E731
    run("customer create --actor alice --code ACME --name Acme")
    hold = run("customer credit-hold 1 --actor alice --on 2026-12-20 --reason dispute")
    assert hold["status"] == "active" and hold["source"] == "manual"
    assert run("customer credit-holds 1")[0]["reason"] == "dispute"
    released = run("customer credit-hold-release 1 --actor alice --on 2026-12-22 --reason settled")
    assert released["status"] == "released"
    assert run("invoice credit-hold-sweep --actor alice --as-of 2026-12-23")["placed"] == []
    run("consumable create --actor alice --code WIPE --name Wipes --unit pack --reorder-level 5")
    run("consumable receive 1 --actor alice --on 2026-12-01 --quantity 20 --unit-cost-cents 100")
    run("consumable issue 1 --actor alice --on 2026-12-20 --quantity 16")
    assert run("consumable show 1")["code"] == "WIPE"
    moves = run("consumable movements 1 --kind issue")
    assert [row["quantity"] for row in moves] == [-16]
    reorder = run("consumable reorder --as-of 2026-12-31 --window-days 30 --lead-days 14")
    assert reorder[0]["code"] == "WIPE" and reorder[0]["suggested_qty"] == 8


def test_programme_and_promise_cli(db: Path, capsys: Capsys) -> None:
    with Store.open(db, create=True) as store:
        _customer_id, invoice_id = draft_invoice(store, "INV-C5")
        transition_invoice(
            store, actor=ACTOR, invoice_id=invoice_id, target=InvoiceStatus.ISSUED, on="2026-11-01"
        )
        balance = invoice_balance(store, invoice_id).balance_cents
        promise = record_promise(
            store,
            actor=ACTOR,
            invoice_id=invoice_id,
            promised_on="2026-12-20",
            amount_cents=balance,
            recorded_on="2026-12-10",
        )
    run = lambda command: command_json(db, capsys, command)  # noqa: E731
    moved = run(
        f"invoice promise-renegotiate --promise {promise.id} --actor alice"
        " --on 2026-12-15 --promised-on 2027-01-05 --reason 'more time'"
    )
    assert moved["promised_on"] == "2027-01-05"
    history = run(f"invoice promise-history {invoice_id}")
    assert history[0]["old_promised_on"] == "2026-12-20"
    entry = run(
        "internal-audit plan-entry --actor alice --year 2027 --area Torque"
        " --risk medium --owner qm --first-planned-on 2027-02-15"
    )
    link = run(
        f"internal-audit programme-schedule {entry['id']} --actor alice --on 2027-01-10"
        " --planned-on 2027-02-15 --code IA-C5 --lead-auditor qm"
    )
    assert link["planned_on"] == "2027-02-15"
    outcomes = run(f"internal-audit programme-outcomes {entry['id']}")
    assert [row["status"] for row in outcomes] == ["planned", "unscheduled"]
    assert (
        run(f"internal-audit programme-sync {entry['id']} --actor alice")["status"] == "scheduled"
    )
    audit = run(
        "internal-audit create --actor alice --code IA-C6 --title Torque"
        " --scope Torque --lead-auditor qm --planned-on 2027-08-20"
    )
    linked = run(
        f"internal-audit programme-link {entry['id']} --audit {audit['id']} --actor alice"
        " --on 2027-01-11 --planned-on 2027-08-15"
    )
    assert linked["audit_id"] == audit["id"]
    assert cli_json(db, capsys, "internal-audit", "list")[0]["code"] == "IA-C5"
