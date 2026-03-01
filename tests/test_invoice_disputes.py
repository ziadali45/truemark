"""Invoice dispute workflow, credit linkage and aging."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_exit, cli_json, make_completed_job
from truemark.billing import create_invoice, transition_invoice
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.invoice_disputes import (
    dispute_aging,
    dispute_categories,
    dispute_summary,
    list_disputes,
    open_dispute,
    resolve_dispute,
    respond_dispute,
    withdraw_dispute,
)
from truemark.payments import invoice_balance
from truemark.payments_credit import list_credit_notes
from truemark.specs import InvoiceStatus
from truemark.store import Store


def _invoice(store: Store, job_code: str = "JOB-D1", number: str = "INV-D1") -> int:
    job = make_completed_job(store, code=job_code)
    invoice = create_invoice(
        store,
        actor=ACTOR,
        customer_id=job_customer(store, job.id),
        number=number,
        job_ids=[job.id],
    )
    transition_invoice(
        store,
        actor=ACTOR,
        invoice_id=invoice.id,
        target=InvoiceStatus.ISSUED,
        on="2026-01-05",
    )
    return invoice.id


def job_customer(store: Store, job_id: int) -> int:
    row = store.query_one(
        "SELECT i.customer_id FROM calibration_jobs j"
        " JOIN instruments i ON i.id = j.instrument_id WHERE j.id = ?",
        (job_id,),
    )
    if row is None:
        raise AssertionError("seeded job has no customer")
    return int(row["customer_id"])


def _open(store: Store, invoice_id: int, code: str = "DSP-1", cents: int = 5000) -> int:
    dispute = open_dispute(
        store,
        actor=ACTOR,
        code=code,
        invoice_id=invoice_id,
        category="price",
        disputed_cents=cents,
        reason="Quoted price was lower",
        opened_on="2026-01-10",
    )
    return dispute.id


def test_open_dispute_guards_balance_and_status(store: Store) -> None:
    invoice_id = _invoice(store)
    balance = invoice_balance(store, invoice_id).balance_cents
    dispute_id = _open(store, invoice_id, cents=balance - 1000)
    with pytest.raises(BlockedError, match="exceeds"):
        _open(store, invoice_id, code="DSP-2", cents=1001)
    _open(store, invoice_id, code="DSP-3", cents=1000)
    with pytest.raises(ValidationError, match="category"):
        open_dispute(
            store,
            actor=ACTOR,
            code="DSP-4",
            invoice_id=invoice_id,
            category="rudeness",
            disputed_cents=1,
            reason="x",
            opened_on="2026-01-10",
        )
    with pytest.raises(ValidationError, match="positive"):
        _open(store, invoice_id, code="DSP-5", cents=0)
    listed = list_disputes(store, invoice_id=invoice_id, status="open")
    assert [row.id for row in listed] == [dispute_id, listed[1].id]
    draft_job = make_completed_job(store, code="JOB-D2")
    draft = create_invoice(
        store,
        actor=ACTOR,
        customer_id=job_customer(store, draft_job.id),
        number="INV-D2",
        job_ids=[draft_job.id],
    )
    with pytest.raises(BlockedError, match="only issued"):
        _open(store, draft.id, code="DSP-6", cents=100)


def test_respond_then_credit_resolution_links_note(store: Store) -> None:
    invoice_id = _invoice(store)
    before = invoice_balance(store, invoice_id).balance_cents
    dispute_id = _open(store, invoice_id, cents=5000)
    with pytest.raises(InvalidTransitionError, match="not responded"):
        resolve_dispute(
            store,
            actor=ACTOR,
            dispute_id=dispute_id,
            outcome="no_action",
            resolved_on="2026-01-12",
        )
    responded = respond_dispute(
        store,
        actor="billing",
        dispute_id=dispute_id,
        response="Quote excluded the second point",
        responded_on="2026-01-12",
    )
    assert responded.status == "responded"
    assert responded.responded_by == "billing"
    resolved = resolve_dispute(
        store,
        actor=ACTOR,
        dispute_id=dispute_id,
        outcome="credit",
        resolved_on="2026-01-15",
        credit_code="CN-D1",
        credit_cents=4500,
    )
    assert resolved.status == "resolved"
    assert resolved.resolution == "credit"
    notes = list_credit_notes(store, invoice_id)
    assert len(notes) == 1
    assert resolved.credit_note_id == notes[0].id
    assert notes[0].amount_cents == 4500
    assert invoice_balance(store, invoice_id).balance_cents == before - 4500


def _respond(store: Store, dispute_id: int, on: str = "2026-01-11") -> None:
    fields = {"actor": ACTOR, "dispute_id": dispute_id, "response": "Checking", "responded_on": on}
    respond_dispute(store, **fields)


def _resolve(store: Store, dispute_id: int, outcome: str, **extra: object) -> object:
    fields: dict[str, object] = {
        "actor": ACTOR,
        "dispute_id": dispute_id,
        "outcome": outcome,
        "resolved_on": "2026-01-16",
        **extra,
    }
    return resolve_dispute(store, **fields)  # type: ignore[arg-type]


def test_reject_withdraw_and_resolution_guards(store: Store) -> None:
    invoice_id = _invoice(store)
    rejected_id = _open(store, invoice_id, code="DSP-R", cents=2000)
    _respond(store, rejected_id)
    rejected = _resolve(store, rejected_id, "rejected")
    assert rejected.status == "rejected"  # type: ignore[attr-defined]
    assert rejected.credit_note_id is None  # type: ignore[attr-defined]
    withdrawn_id = _open(store, invoice_id, code="DSP-W", cents=1000)
    withdrawn = withdraw_dispute(
        store, actor=ACTOR, dispute_id=withdrawn_id, withdrawn_on="2026-01-14"
    )
    assert withdrawn.status == "withdrawn"
    with pytest.raises(BlockedError, match="cannot withdraw"):
        withdraw_dispute(store, actor=ACTOR, dispute_id=withdrawn_id, withdrawn_on="2026-01-15")
    guarded_id = _open(store, invoice_id, code="DSP-G", cents=3000)
    _respond(store, guarded_id)
    with pytest.raises(ValidationError, match="credit_code"):
        _resolve(store, guarded_id, "credit")
    with pytest.raises(ValidationError, match="within the disputed"):
        _resolve(store, guarded_id, "credit", credit_code="CN-G", credit_cents=3001)
    with pytest.raises(ValidationError, match="only applies"):
        _resolve(store, guarded_id, "rebill", credit_code="CN-G")
    with pytest.raises(ValidationError, match="outcome"):
        _resolve(store, guarded_id, "shrug")


def test_dispute_aging_buckets_and_summary(store: Store) -> None:
    invoice_id = _invoice(store)
    _open(store, invoice_id, code="DSP-A1", cents=1000)
    older = open_dispute(
        store,
        actor=ACTOR,
        code="DSP-A2",
        invoice_id=invoice_id,
        category="tax",
        disputed_cents=2000,
        reason="VAT rate",
        opened_on="2025-11-01",
    )
    _respond(store, older.id, on="2025-11-05")
    aging = dispute_aging(store, as_of="2026-01-15")
    assert [row.bucket for row in aging] == ["0-7", "8-30", "31-60", "61+"]
    assert [row.disputes for row in aging] == [1, 0, 0, 1]
    assert aging[0].disputed_cents == 1000
    assert aging[3].disputed_cents == 2000
    assert str(aging[3].oldest_opened_on) == "2025-11-01"
    assert aging[1].oldest_opened_on is None
    summary = {row.status: row for row in dispute_summary(store)}
    assert summary["open"].disputes == 1
    assert summary["responded"].disputed_cents == 2000
    assert summary["resolved"].disputes == 0
    assert summary["resolved"].credited_cents == 0


def test_dispute_cli_round_trip(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with Store.open(db, create=True) as seeded:
        invoice_id = _invoice(seeded)
    opened = cli_json(
        db,
        capsys,
        "invoice",
        "dispute-open",
        str(invoice_id),
        "--actor",
        ACTOR,
        "--code",
        "DSP-CLI",
        "--category",
        "price",
        "--amount",
        "50.00",
        "--reason",
        "Quote was lower",
        "--on",
        "2026-01-10",
    )
    assert opened["status"] == "open"
    assert opened["disputed_cents"] == 5000
    dispute_id = str(opened["id"])
    responded = cli_json(
        db,
        capsys,
        "invoice",
        "dispute-respond",
        dispute_id,
        "--actor",
        ACTOR,
        "--response",
        "Second point was extra",
        "--on",
        "2026-01-12",
    )
    assert responded["status"] == "responded"
    resolved = cli_json(
        db,
        capsys,
        "invoice",
        "dispute-resolve",
        dispute_id,
        "--actor",
        ACTOR,
        "--outcome",
        "credit",
        "--credit-code",
        "CN-CLI",
        "--amount",
        "45.00",
        "--on",
        "2026-01-15",
    )
    assert resolved["status"] == "resolved"
    assert resolved["credit_note_id"] is not None
    listed = cli_json(db, capsys, "invoice", "disputes", "--status", "resolved")
    assert listed[0]["code"] == "DSP-CLI"
    aging = cli_json(db, capsys, "invoice", "dispute-aging", "--as-of", "2026-01-15")
    assert [row["disputes"] for row in aging] == [0, 0, 0, 0]
    summary = cli_json(db, capsys, "invoice", "dispute-summary")
    resolved_row = next(row for row in summary if row["status"] == "resolved")
    assert resolved_row["credited_cents"] == 4500
    refused = cli_exit(
        db,
        capsys,
        "invoice",
        "dispute-withdraw",
        dispute_id,
        "--actor",
        ACTOR,
        "--on",
        "2026-01-16",
    )
    assert refused != 0


def test_dispute_categories_credit_share_and_median(store: Store) -> None:
    invoice_id = _invoice(store)
    credited_id = _open(store, invoice_id, code="DSP-C1", cents=4000)
    _respond(store, credited_id)
    _resolve(store, credited_id, "credit", credit_code="CN-C1", credit_cents=3000)
    rejected_id = _open(store, invoice_id, code="DSP-C2", cents=2000)
    _respond(store, rejected_id)
    _resolve(store, rejected_id, "rejected")
    _open(store, invoice_id, code="DSP-C3", cents=1000)
    report = {row.category: row for row in dispute_categories(store)}
    price = report["price"]
    assert price.disputes == 3
    assert price.still_open == 1
    assert price.disputed_cents == 7000
    assert price.credited_cents == 3000
    assert price.credit_share_pct == 42.9
    assert price.median_days_to_resolve == 6.0
    tax = report["tax"]
    assert tax.disputes == 0
    assert tax.credit_share_pct == 0.0
    assert tax.median_days_to_resolve is None
