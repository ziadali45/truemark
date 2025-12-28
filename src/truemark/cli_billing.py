"""Invoice CLI commands.

Invoices are drafted from completed jobs, issued, paid and
credited; reminders and balances hang off the same group so the
money trail for one invoice is readable in one place.
"""

import argparse

from truemark import cli_common as cc
from truemark import credit_holds, dunning, dunning_promises, dunning_report
from truemark.billing import create_invoice, get_invoice, list_invoices, transition_invoice
from truemark.money import format_cents, parse_cents
from truemark.payments import invoice_balance, list_payments, record_payment
from truemark.payments_credit import issue_credit_note, list_credit_notes
from truemark.render import to_jsonable
from truemark.specs import Invoice, InvoiceStatus
from truemark.store import Store
from truemark.validation import parse_enum


def invoice_payload(invoice: Invoice) -> dict[str, object]:
    payload: dict[str, object] = to_jsonable(invoice)
    payload["total"] = format_cents(invoice.total_cents)
    return payload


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
                currency=args.currency or "EGP",
            )
        )
    )
    parser = cc.add_leaf(
        group,
        "create",
        "draft an invoice",
        create,
        actor=True,
        required_ids=("--customer",),
        flags=("--number",),
        optional_flags=("--currency",),
    )
    parser.add_argument("--jobs", type=int, nargs="+", required=True, help="job ids to bill")
    listing = cc.table_handler(
        lambda store, args: [
            invoice_payload(invoice)
            for invoice in list_invoices(
                store,
                status=parse_enum("status", InvoiceStatus, args.status) if args.status else None,
                **cc.page_kwargs(args),
            )
        ],
        cc.cols("id number customer_id status total"),
    )
    cc.add_list_leaf(group, "list invoices", listing, status=True)
    cc.add_show_leaf(
        group,
        "show one invoice",
        lambda store, invoice_id: invoice_payload(get_invoice(store, invoice_id)),
    )
    transition = cc.fields_handler(
        lambda store, args: invoice_payload(
            transition_invoice(
                store,
                actor=args.actor,
                invoice_id=args.id,
                target=parse_enum("status", InvoiceStatus, args.target),
                on=args.on,
            )
        )
    )
    parser = cc.add_id_leaf(
        group,
        "transition",
        "move an invoice to a new status",
        transition,
        actor=True,
        optional_flags=("--on",),
    )
    parser.add_argument("--to", dest="target", required=True, help="target invoice status")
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
    cc.add_id_leaf(
        group,
        "pay",
        "record a payment",
        pay,
        actor=True,
        on=True,
        flags=("--amount", "--method"),
        optional_flags=("--reference",),
    )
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
    cc.add_id_leaf(
        group,
        "credit-note",
        "issue a credit note",
        credit,
        actor=True,
        on=True,
        flags=("--code", "--amount", "--reason"),
    )
    balance = cc.fields_handler(lambda store, args: invoice_balance(store, args.id))
    cc.add_id_leaf(group, "balance", "show invoice balance", balance)
    cc.add_id_table_leaf(
        group,
        "payments",
        "list payments",
        lambda store, args: list_payments(store, args.id),
        cc.cols("id amount_cents method reference received_on recorded_by"),
    )
    cc.add_id_table_leaf(
        group,
        "credit-notes",
        "list credit notes",
        lambda store, args: list_credit_notes(store, args.id),
        cc.cols("id code amount_cents reason issued_on issued_by"),
    )
    remind = cc.fields_handler(
        lambda store, args: dunning.record_reminder(
            store,
            actor=args.actor,
            invoice_id=args.id,
            level=args.level,
            sent_on=args.on,
            channel=args.channel or "email",
            note=args.note or "",
        )
    )
    parser = cc.add_id_leaf(
        group,
        "remind",
        "record a payment reminder",
        remind,
        actor=True,
        on=True,
        note=True,
        optional_flags=("--channel",),
    )
    parser.add_argument("--level", type=int, required=True, help="1 to 4")
    promise = cc.fields_handler(
        lambda store, args: dunning_promises.record_promise(
            store,
            actor=args.actor,
            invoice_id=args.id,
            promised_on=args.promised_on,
            amount_cents=parse_cents("amount", args.amount),
            recorded_on=args.on,
            note=args.note or "",
        )
    )
    cc.add_id_leaf(
        group,
        "promise",
        "record a promise to pay",
        promise,
        actor=True,
        on=True,
        note=True,
        flags=("--amount", "--promised-on"),
    )
    cc.add_id_table_leaf(
        group,
        "reminders",
        "list payment reminders",
        lambda store, args: dunning.list_reminders(store, args.id),
        cc.cols("id level sent_on sent_by channel note"),
    )
    cc.add_id_table_leaf(
        group,
        "promises",
        "list promises to pay",
        lambda store, args: dunning_promises.list_promises(store, args.id),
        cc.cols("id promised_on amount_cents status recorded_by resolved_on"),
    )
    cc.add_id_table_leaf(
        group,
        "dunning-schedule",
        "reminder schedule for an invoice",
        lambda store, args: dunning_report.invoice_schedule(store, args.id),
        cc.cols("level send_on channel action hold_new_work already_sent"),
    )
    cc.add_table_leaf(
        group,
        "dunning-effectiveness",
        "reminder response by level",
        lambda store, args: dunning_report.effectiveness(store),
        cc.cols("level reminders invoices responded response_percent collected_cents"),
    )
    renegotiate = cc.fields_handler(
        lambda store, args: dunning_promises.renegotiate_promise(
            store,
            actor=args.actor,
            promise_id=args.promise,
            new_promised_on=args.promised_on,
            renegotiated_on=args.on,
            reason=args.reason,
            amount_cents=parse_cents("amount", args.amount) if args.amount else None,
        )
    )
    cc.add_leaf(
        group,
        "promise-renegotiate",
        "renegotiate a promise to pay",
        renegotiate,
        actor=True,
        on=True,
        required_ids=("--promise",),
        flags=("--promised-on", "--reason"),
        optional_flags=("--amount",),
    )
    cc.add_id_table_leaf(
        group,
        "promise-history",
        "promise renegotiation history",
        lambda store, args: dunning_promises.renegotiation_history(store, args.id),
        cc.cols(
            "promise_id old_promised_on new_promised_on old_amount_cents"
            " new_amount_cents reason renegotiated_on"
        ),
    )

    def sweep(store: Store, args: argparse.Namespace) -> dict[str, object]:
        result = credit_holds.sweep_holds(store, actor=args.actor, as_of=cc.as_of_text(args))
        return {
            "placed": [hold.id for hold in result.placed],
            "released": [hold.id for hold in result.released],
            "placed_customers": [hold.customer_id for hold in result.placed],
            "released_customers": [hold.customer_id for hold in result.released],
        }

    cc.add_leaf(
        group,
        "credit-hold-sweep",
        "place and release level-4 credit holds",
        cc.fields_handler(sweep),
        actor=True,
        as_of=True,
    )
