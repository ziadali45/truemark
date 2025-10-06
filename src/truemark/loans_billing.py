"""Loan invoicing and loan reports.

A returned customer loan is billed on its own invoice: one
line carrying the rental, overdue and damage total less any
deposit applied, linked back to the loan so it can never be
billed twice. Branch loans are internal transfers and are
reported, not invoiced. Overdue and summary reports read the
same charge calculation the invoice uses.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.billing import get_invoice
from truemark.currency import require_currency
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError
from truemark.loans import InstrumentLoan, get_loan, loan_charges
from truemark.specs import Invoice
from truemark.store import Store
from truemark.validation import require_code


def invoice_loan(
    store: Store, *, actor: str, loan_id: int, number: str, currency: str = "EGP"
) -> Invoice:
    """Bill a returned customer loan on a new draft invoice."""
    number = require_code("number", number)
    currency = require_currency("currency", currency)
    with store.mutation(actor) as actor:
        loan = get_loan(store, loan_id)
        records.require_status("instrument loan", loan.code, loan.status, "returned")
        if loan.customer_id is None:
            raise BlockedError(f"loan {loan.code} is a branch loan and is not invoiced")
        if store.query_one("SELECT id FROM invoices WHERE number = ?", (number,)):
            raise ConflictError(f"invoice number already exists: {number}")
        charges = loan_charges(loan)
        invoice_id = records.insert_fields(
            store,
            "invoices",
            {"customer_id": loan.customer_id, "number": number, "currency": currency},
        )
        description = (
            f"Instrument loan {loan.code}: rental {charges.rental_cents},"
            f" overdue {charges.overdue_cents}, damage {charges.damage_cents},"
            f" deposit applied {charges.deposit_applied_cents} (cents)"
        )
        records.insert_fields(
            store,
            "invoice_lines",
            {
                "invoice_id": invoice_id,
                "loan_id": loan.id,
                "description": description,
                "amount_cents": charges.amount_due_cents,
            },
        )
        records.update_fields(
            store, "instrument_loans", loan.id, {"status": "invoiced", "invoice_id": invoice_id}
        )
        records.audit_change(
            store, actor, "instrument_loan.invoice", "instrument_loan", loan.id, number
        )
    return get_invoice(store, invoice_id)


class OverdueLoan(NamedTuple):
    loan_id: int
    code: str
    instrument_code: str
    borrower: str
    due_on: date
    days_overdue: int
    overdue_cents: int
    deposit_cents: int


def overdue_loans(store: Store, *, as_of: str) -> list[OverdueLoan]:
    """Active loans past their due date, worst first."""
    day = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT l.id, l.code, i.code AS instrument_code,"
        " COALESCE(c.code, b.code) AS borrower, l.due_on,"
        " l.overdue_rate_cents, l.deposit_cents"
        " FROM instrument_loans l"
        " JOIN instruments i ON i.id = l.instrument_id"
        " LEFT JOIN customers c ON c.id = l.customer_id"
        " LEFT JOIN branches b ON b.id = l.branch_id"
        " WHERE l.status = 'active' AND l.due_on < ? ORDER BY l.due_on, l.code",
        (day.isoformat(),),
    )
    result: list[OverdueLoan] = []
    for row in rows:
        due = date.fromisoformat(str(row["due_on"]))
        days = (day - due).days
        result.append(
            OverdueLoan(
                loan_id=int(row["id"]),
                code=str(row["code"]),
                instrument_code=str(row["instrument_code"]),
                borrower=str(row["borrower"]),
                due_on=due,
                days_overdue=days,
                overdue_cents=days * int(row["overdue_rate_cents"]),
                deposit_cents=int(row["deposit_cents"]),
            )
        )
    return result


class LoanSummary(NamedTuple):
    status: str
    loans: int
    deposits_held_cents: int
    damage_cents: int


def loan_summary(store: Store) -> list[LoanSummary]:
    return records.list_records(
        store,
        LoanSummary,
        "SELECT status, COUNT(*) AS loans,"
        " COALESCE(SUM(CASE WHEN deposit_status = 'held'"
        " THEN deposit_cents ELSE 0 END), 0) AS deposits_held_cents,"
        " COALESCE(SUM(damage_cents), 0) AS damage_cents"
        " FROM instrument_loans GROUP BY status ORDER BY status",
    )


def charges_for(store: Store, loan_id: int, *, as_of: str | None = None) -> object:
    loan: InstrumentLoan = get_loan(store, loan_id)
    day = parse_date("as_of", as_of) if as_of else None
    return loan_charges(loan, as_of=day)
