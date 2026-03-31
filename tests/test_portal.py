"""Customer portal pack: data and Markdown rendering."""

from helpers import make_completed_job, make_instrument
from truemark.portal import build_customer_pack, render_pack_markdown
from truemark.specs import Customer
from truemark.store import Store


def test_customer_pack_summary_and_markdown(store: Store, customer: Customer) -> None:
    make_instrument(store, customer.id)
    pack = build_customer_pack(store, customer_id=customer.id, as_of="2027-01-15")
    assert pack["customer"]["code"] == customer.code
    assert pack["summary"]["instruments_total"] == 1
    assert pack["summary"]["instruments_due_soon"] == 1
    assert pack["summary"]["instruments_overdue"] == 0
    assert pack["summary"]["outstanding_cents"] == 0
    assert pack["instruments"][0]["due_state"] == "due_soon"
    markdown = render_pack_markdown(pack)
    assert customer.name in markdown
    assert "due_soon" in markdown
    assert "## Current certificates" in markdown
    later = build_customer_pack(store, customer_id=customer.id, as_of="2027-03-01")
    assert later["summary"]["instruments_overdue"] == 1


def test_customer_pack_includes_jobs_and_certificates(store: Store) -> None:
    job = make_completed_job(store)
    instrument = store.query_one(
        "SELECT customer_id FROM instruments WHERE id = ?", (job.instrument_id,)
    )
    assert instrument is not None
    pack = build_customer_pack(
        store, customer_id=int(instrument["customer_id"]), as_of="2026-12-20"
    )
    assert pack["recent_jobs"][0]["code"] == job.code
    assert pack["recent_jobs"][0]["status"] == "completed"
    assert pack["current_certificates"] == []
    assert pack["invoices"] == []


def test_render_pack_markdown_full_sections() -> None:
    pack = {
        "customer": {"code": "ACME", "name": "Acme", "email": "a@example.com"},
        "as_of": "2026-12-25",
        "instruments": [
            {
                "code": "CAL-1",
                "description": "Caliper",
                "serial_number": "SN-1",
                "status": "active",
                "last_calibrated_on": "2026-01-31",
                "next_due_on": "2027-01-31",
                "due_state": "current",
            }
        ],
        "recent_jobs": [
            {
                "code": "JOB-1",
                "instrument_code": "CAL-1",
                "status": "completed",
                "received_on": "2026-12-01",
                "promised_on": "2026-12-15",
            }
        ],
        "current_certificates": [
            {
                "number": "CERT-1",
                "instrument_code": "CAL-1",
                "issued_on": "2026-12-10",
                "result": "pass",
            }
        ],
        "invoices": [{"number": "INV-1", "status": "issued", "total_cents": 12500}],
        "summary": {
            "instruments_total": 1,
            "instruments_overdue": 0,
            "instruments_due_soon": 0,
            "outstanding_cents": 12500,
        },
    }
    markdown = render_pack_markdown(pack)
    assert "CERT-1 for CAL-1, issued 2026-12-10, result pass" in markdown
    assert "JOB-1 (CAL-1): completed" in markdown
    assert "INV-1: issued, 12500 cents" in markdown
    assert "Outstanding balance: 12500 cents" in markdown
