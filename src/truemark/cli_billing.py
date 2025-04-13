"""Invoice CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import dunning
from truemark.billing import create_invoice, get_invoice, list_invoices, transition_invoice
from truemark.errors import ValidationError
from truemark.money import format_cents, parse_cents
from truemark.payments import invoice_balance, list_payments, record_payment
from truemark.payments_credit import issue_credit_note, list_credit_notes
from truemark.render import to_jsonable
from truemark.specs import Invoice, InvoiceStatus


def invoice_payload(invoice: Invoice) -> dict[str, object]:
    payload: dict[str, object] = to_jsonable(invoice)
    payload["total"] = format_cents(invoice.total_cents)
    return payload


def parse_invoice_status(value: str) -> InvoiceStatus:
    try:
        return InvoiceStatus(value.strip().lower())
    except ValueError:
        names = ", ".join(status.value for status in InvoiceStatus)
        raise ValidationError(f"status must be one of: {names}; got {value!r}") from None


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "invoice", "invoices")
    create = cc.fields_handler(
        lambda store, args: invoice_payload(
            create_invoice(
                store,
                actor=args.actor,
                customer_id=args.customer,
                number=args.number,
                job_ids=args.jobs,
                currency=args.currency,
            )
        )
    )
    parser = cc.add_leaf(group, "create", "draft an invoice", create, actor=True)
    parser.add_argument("--customer", type=int, required=True)
    parser.add_argument("--number", required=True)
    parser.add_argument("--jobs", type=int, nargs="+", required=True)
    parser.add_argument("--currency", default="EGP")
    listing = cc.table_handler(
        lambda store, args: [
            invoice_payload(invoice)
            for invoice in list_invoices(
                store,
                status=parse_invoice_status(args.status) if args.status else None,
                **cc.page_kwargs(args),
            )
        ],
        ["id", "number", "customer_id", "status", "total"],
    )
    parser = cc.add_list_leaf(group, "list invoices", listing)
    parser.add_argument("--status")
    show = cc.fields_handler(lambda store, args: invoice_payload(get_invoice(store, args.id)))
    cc.add_id_leaf(group, "show", "show one invoice", show)
    transition = cc.fields_handler(
        lambda store, args: invoice_payload(
            transition_invoice(
                store,
                actor=args.actor,
                invoice_id=args.id,
                target=parse_invoice_status(args.target),
                on=args.on,
            )
        )
    )
    parser = cc.add_id_leaf(
        group, "transition", "move an invoice to a new status", transition, actor=True
    )
    parser.add_argument("--to", dest="target", required=True)
    parser.add_argument("--on", help="issue date YYYY-MM-DD")
    pay = cc.fields_handler(
        lambda store, args: record_payment(
            store,
            actor=args.actor,
            invoice_id=args.id,
            amount_cents=parse_cents("amount", args.amount),
            method=args.method,
            received_on=args.on,
            reference=args.reference,
        )
    )
    parser = cc.add_id_leaf(group, "pay", "record a payment", pay, actor=True)
    parser.add_argument("--amount", required=True, help="decimal amount, e.g. 120.50")
    parser.add_argument("--method", required=True, help="bank_transfer, card, cash, cheque, other")
    parser.add_argument("--on", required=True, help="received date YYYY-MM-DD")
    parser.add_argument("--reference", help="bank or cheque reference")
    credit = cc.fields_handler(
        lambda store, args: issue_credit_note(
            store,
            actor=args.actor,
            code=args.code,
            invoice_id=args.id,
            amount_cents=parse_cents("amount", args.amount),
            reason=args.reason,
            issued_on=args.on,
        )
    )
    parser = cc.add_id_leaf(group, "credit-note", "issue a credit note", credit, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--amount", required=True, help="decimal amount, e.g. 120.50")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--on", required=True, help="issue date YYYY-MM-DD")
    balance = cc.fields_handler(lambda store, args: invoice_balance(store, args.id))
    cc.add_id_leaf(group, "balance", "show invoice balance", balance)
    cc.add_id_table_leaf(
        group,
        "payments",
        "list payments",
        lambda store, args: list_payments(store, args.id),
        ["id", "amount_cents", "method", "reference", "received_on", "recorded_by"],
    )
    cc.add_id_table_leaf(
        group,
        "credit-notes",
        "list credit notes",
        lambda store, args: list_credit_notes(store, args.id),
        ["id", "code", "amount_cents", "reason", "issued_on", "issued_by"],
    )
    remind = cc.fields_handler(
        lambda store, args: dunning.record_reminder(
            store,
            actor=args.actor,
            invoice_id=args.id,
            level=args.level,
            sent_on=args.on,
            channel=args.channel,
            note=args.note,
        )
    )
    parser = cc.add_id_leaf(group, "remind", "record a payment reminder", remind, actor=True)
    parser.add_argument("--level", type=int, required=True, help="1, 2 or 3")
    parser.add_argument("--on", required=True, help="sent date YYYY-MM-DD")
    parser.add_argument("--channel", default="email", help="email, phone, letter or other")
    parser.add_argument("--note", default="")
    cc.add_id_table_leaf(
        group,
        "reminders",
        "list payment reminders",
        lambda store, args: dunning.list_reminders(store, args.id),
        ["id", "level", "sent_on", "sent_by", "channel", "note"],
    )
