"""Invoice CLI commands."""

import argparse

from truemark.billing import (
    create_invoice,
    get_invoice,
    list_invoices,
    transition_invoice,
)
from truemark.cli_common import add_group, add_leaf
from truemark.errors import ValidationError
from truemark.money import format_cents
from truemark.render import render_fields, render_table, to_jsonable
from truemark.specs import Invoice, InvoiceStatus
from truemark.store import Store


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


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    invoice = create_invoice(
        store,
        actor=args.actor,
        customer_id=args.customer,
        number=args.number,
        job_ids=args.jobs,
    )
    return invoice_payload(invoice), render_fields(invoice_payload(invoice))


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    invoices = list_invoices(
        store, status=parse_invoice_status(args.status) if args.status else None
    )
    payload = [invoice_payload(invoice) for invoice in invoices]
    return payload, render_table(payload, ["id", "number", "customer_id", "status", "total"])


def _show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    invoice = get_invoice(store, args.id)
    return invoice_payload(invoice), render_fields(invoice_payload(invoice))


def _transition(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    invoice = transition_invoice(
        store,
        actor=args.actor,
        invoice_id=args.id,
        target=parse_invoice_status(args.target),
        on=args.on,
    )
    return invoice_payload(invoice), render_fields(invoice_payload(invoice))


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = add_group(subparsers, "invoice", "invoices")
    parser = add_leaf(group, "create", "draft an invoice", _create, actor=True)
    parser.add_argument("--customer", type=int, required=True)
    parser.add_argument("--number", required=True)
    parser.add_argument("--jobs", type=int, nargs="+", required=True)
    parser = add_leaf(group, "list", "list invoices", _list)
    parser.add_argument("--status")
    parser = add_leaf(group, "show", "show one invoice", _show)
    parser.add_argument("id", type=int)
    parser = add_leaf(
        group, "transition", "move an invoice to a new status", _transition, actor=True
    )
    parser.add_argument("id", type=int)
    parser.add_argument("--to", dest="target", required=True)
    parser.add_argument("--on", help="issue date YYYY-MM-DD")
