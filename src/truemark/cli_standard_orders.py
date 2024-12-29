"""External standard recalibration order CLI commands."""

import argparse
from datetime import date

from truemark import cli_common as cc
from truemark import standard_orders_receive as sor
from truemark.money import parse_cents
from truemark.standard_orders import create_order, list_orders
from truemark.store import Store


def _as_of(args: argparse.Namespace) -> str:
    return str(args.as_of or date.today().isoformat())


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "standard-order", "external recalibration orders")

    def create(store: Store, args: argparse.Namespace) -> object:
        fields = {
            "actor": args.actor,
            "code": args.code,
            "standard_id": args.standard,
            "vendor": args.vendor,
            "ordered_on": args.ordered_on,
            "expected_on": args.expected_on,
            "notes": args.notes or "",
            "cost_cents": parse_cents("cost", args.cost) if args.cost else 0,
        }
        return create_order(store, **fields)

    create_handler = cc.fields_handler(create)
    parser = cc.add_leaf(
        group, "create", "order external recalibration", create_handler, actor=True
    )
    for flag in ("--code", "--vendor", "--ordered-on"):
        parser.add_argument(flag, required=True)
    parser.add_argument("--standard", type=int, required=True)
    for flag in ("--expected-on", "--cost", "--notes"):
        parser.add_argument(flag)
    listing = cc.table_handler(
        lambda store, args: list_orders(store, standard_id=args.standard, status=args.status),
        [
            "id",
            "code",
            "standard_id",
            "vendor",
            "status",
            "ordered_on",
            "expected_on",
            "cost_cents",
        ],
    )
    parser = cc.add_leaf(group, "list", "list recalibration orders", listing)
    parser.add_argument("--standard", type=int)
    parser.add_argument("--status", choices=("draft", "sent", "received", "cancelled"))
    send = cc.fields_handler(
        lambda store, args: sor.send_order(
            store, actor=args.actor, order_id=args.id, sent_on=args.sent_on
        )
    )
    parser = cc.add_id_leaf(group, "send", "send a standard out", send, actor=True)
    parser.add_argument("--sent-on", required=True, help="date the standard left the lab")

    def receive(store: Store, args: argparse.Namespace) -> object:
        fields = {
            "actor": args.actor,
            "order_id": args.id,
            "received_on": args.received_on,
            "calibrated_on": args.calibrated_on,
            "expires_on": args.expires_on,
            "traceability_ref": args.traceability_ref,
        }
        return sor.receive_order(store, **fields)

    parser = cc.add_id_leaf(
        group, "receive", "receive a recalibrated standard", cc.fields_handler(receive), actor=True
    )
    for flag in ("--received-on", "--calibrated-on", "--expires-on", "--traceability-ref"):
        parser.add_argument(flag, required=True)
    cancel = cc.fields_handler(
        lambda store, args: sor.cancel_order(store, actor=args.actor, order_id=args.id)
    )
    cc.add_id_leaf(group, "cancel", "cancel an order", cancel, actor=True)
    overdue = cc.table_handler(
        lambda store, args: sor.overdue_orders(store, as_of=_as_of(args)),
        ["order_code", "standard_code", "vendor", "expected_on", "days_overdue", "level"],
    )
    parser = cc.add_leaf(group, "overdue", "sent orders past expected return", overdue)
    parser.add_argument("--as-of", help="overdue as of YYYY-MM-DD (default today)")
    due = cc.table_handler(
        lambda store, args: sor.standards_due_for_recalibration(
            store, as_of=_as_of(args), within_days=args.within_days
        ),
        ["standard_code", "expires_on", "days_left", "open_order_code"],
    )
    parser = cc.add_leaf(group, "due", "standards due for recalibration", due)
    parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    parser.add_argument("--within-days", type=int, default=90, help="expiry horizon")
