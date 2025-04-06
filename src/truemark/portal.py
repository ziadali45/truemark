"""Customer portal export pack.

One self-contained summary a customer can be handed: their
instruments and due dates, recent jobs, current certificates
and invoice position. Rendered as data plus Markdown; the
laboratory decides how it reaches the customer.
"""

from datetime import date
from typing import Any

from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.store import Store


def _instrument_rows(store: Store, customer_id: int, day: date) -> list[dict[str, Any]]:
    rows = store.query_all(
        "SELECT code, description, serial, status, last_calibrated_on,"
        " next_due_on FROM instruments WHERE customer_id = ? ORDER BY code",
        (customer_id,),
    )
    instruments: list[dict[str, Any]] = []
    for row in rows:
        due = row["next_due_on"]
        state = "unknown"
        if due is not None:
            due_day = date.fromisoformat(str(due))
            state = (
                "overdue"
                if due_day < day
                else ("due_soon" if (due_day - day).days <= 30 else "current")
            )
        instruments.append(
            {
                "code": row["code"],
                "description": row["description"],
                "serial_number": row["serial"],
                "status": row["status"],
                "last_calibrated_on": row["last_calibrated_on"],
                "next_due_on": due,
                "due_state": state,
            }
        )
    return instruments


def _job_rows(store: Store, customer_id: int) -> list[dict[str, Any]]:
    rows = store.query_all(
        "SELECT j.code, j.status, j.received_on, j.promised_on, j.completed_on,"
        " i.code AS instrument_code FROM calibration_jobs j"
        " JOIN instruments i ON i.id = j.instrument_id"
        " WHERE i.customer_id = ? ORDER BY j.received_on DESC, j.code LIMIT 25",
        (customer_id,),
    )
    return [dict(row) for row in rows]


def _certificate_rows(store: Store, customer_id: int) -> list[dict[str, Any]]:
    rows = store.query_all(
        "SELECT c.number, c.issued_on, c.result, i.code AS instrument_code"
        " FROM certificates c"
        " JOIN calibration_jobs j ON j.id = c.job_id"
        " JOIN instruments i ON i.id = j.instrument_id"
        " WHERE i.customer_id = ? AND c.status = 'current'"
        " ORDER BY c.issued_on DESC, c.number LIMIT 25",
        (customer_id,),
    )
    return [dict(row) for row in rows]


def _invoice_rows(store: Store, customer_id: int) -> list[dict[str, Any]]:
    rows = store.query_all(
        "SELECT inv.number, inv.status, inv.issued_on,"
        " COALESCE(SUM(line.amount_cents), 0) AS total_cents"
        " FROM invoices inv LEFT JOIN invoice_lines line ON line.invoice_id = inv.id"
        " WHERE inv.customer_id = ? GROUP BY inv.id"
        " ORDER BY inv.issued_on DESC, inv.number LIMIT 25",
        (customer_id,),
    )
    return [dict(row) for row in rows]


def build_customer_pack(store: Store, *, customer_id: int, as_of: str) -> dict[str, Any]:
    customer = get_customer(store, customer_id)
    day = parse_date("as_of", as_of)
    instruments = _instrument_rows(store, customer_id, day)
    invoices = _invoice_rows(store, customer_id)
    outstanding = sum(int(row["total_cents"]) for row in invoices if row["status"] == "issued")
    return {
        "customer": {
            "code": customer.code,
            "name": customer.name,
            "email": customer.email,
        },
        "as_of": day.isoformat(),
        "instruments": instruments,
        "recent_jobs": _job_rows(store, customer_id),
        "current_certificates": _certificate_rows(store, customer_id),
        "invoices": invoices,
        "summary": {
            "instruments_total": len(instruments),
            "instruments_overdue": sum(1 for item in instruments if item["due_state"] == "overdue"),
            "instruments_due_soon": sum(
                1 for item in instruments if item["due_state"] == "due_soon"
            ),
            "outstanding_cents": outstanding,
        },
    }


def render_pack_markdown(pack: dict[str, Any]) -> str:
    customer = pack["customer"]
    lines = [
        f"# Calibration summary for {customer['name']} ({customer['code']})",
        "",
        f"As of {pack['as_of']}. Instruments: "
        f"{pack['summary']['instruments_total']} "
        f"({pack['summary']['instruments_overdue']} overdue, "
        f"{pack['summary']['instruments_due_soon']} due within 30 days). "
        f"Outstanding balance: {pack['summary']['outstanding_cents']} cents.",
        "",
        "## Instruments",
        "",
    ]
    for item in pack["instruments"]:
        lines.append(
            f"- {item['code']} {item['description']} (serial {item['serial_number']}):"
            f" last calibrated {item['last_calibrated_on'] or 'never'},"
            f" next due {item['next_due_on'] or 'not scheduled'} [{item['due_state']}]"
        )
    lines += ["", "## Current certificates", ""]
    for cert in pack["current_certificates"]:
        lines.append(
            f"- {cert['number']} for {cert['instrument_code']},"
            f" issued {cert['issued_on']}, result {cert['result']}"
        )
    lines += ["", "## Recent jobs", ""]
    for job in pack["recent_jobs"]:
        lines.append(
            f"- {job['code']} ({job['instrument_code']}): {job['status']},"
            f" received {job['received_on']}, promised {job['promised_on']}"
        )
    lines += ["", "## Invoices", ""]
    for invoice in pack["invoices"]:
        lines.append(f"- {invoice['number']}: {invoice['status']}, {invoice['total_cents']} cents")
    return "\n".join(lines) + "\n"
