"""Invoice CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.billing import create_invoice, get_invoice, list_invoices, transition_invoice
from truemark.errors import ValidationError
from truemark.money import format_cents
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
            )
        )
    )
    parser = cc.add_leaf(group, "create", "draft an invoice", create, actor=True)
    parser.add_argument("--customer", type=int, required=True)
    parser.add_argument("--number", required=True)
    parser.add_argument("--jobs", type=int, nargs="+", required=True)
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
