"""Customer portal pack: data and Markdown rendering."""

from helpers import make_completed_job, make_customer, make_instrument
from truemark.portal import build_customer_pack, render_pack_markdown
from truemark.store import Store


def test_customer_pack_summary_and_markdown(store: Store) -> None:
    customer = make_customer(store)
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
