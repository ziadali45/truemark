"""External standard recalibration order CLI commands.

Orders send a standard out to an external lab and record its
return with fresh calibration and expiry dates; overdue orders
and standards approaching expiry are listed for chasing.
"""

import argparse

from truemark import cli_common as cc
from truemark import standard_orders_receive as sor
from truemark.money import parse_cents
from truemark.standard_orders import create_order, list_orders
from truemark.store import Store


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

    cc.add_leaf(
        group,
        "create",
        "order external recalibration",
        cc.fields_handler(create),
        actor=True,
        required_ids=("--standard",),
        flags=("--code", "--vendor", "--ordered-on"),
        optional_flags=("--expected-on", "--cost", "--notes"),
    )
    listing = cc.table_handler(
        lambda store, args: list_orders(store, standard_id=args.standard, status=args.status),
        cc.cols("id code standard_id vendor status ordered_on expected_on cost_cents"),
    )
    cc.add_leaf(
        group, "list", "list recalibration orders", listing, status=True, ids=("--standard",)
    )
    send = cc.fields_handler(
        lambda store, args: sor.send_order(
            store, actor=args.actor, order_id=args.id, sent_on=args.sent_on
        )
    )
    cc.add_id_leaf(group, "send", "send a standard out", send, actor=True, flags=("--sent-on",))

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

    cc.add_id_leaf(
        group,
        "receive",
        "receive a recalibrated standard",
        cc.fields_handler(receive),
        actor=True,
        flags=("--received-on", "--calibrated-on", "--expires-on", "--traceability-ref"),
    )
    cancel = cc.fields_handler(
        lambda store, args: sor.cancel_order(store, actor=args.actor, order_id=args.id)
    )
    cc.add_id_leaf(group, "cancel", "cancel an order", cancel, actor=True)
    overdue = cc.table_handler(
        lambda store, args: sor.overdue_orders(store, as_of=cc.as_of_text(args)),
        cc.cols("order_code standard_code vendor expected_on days_overdue level"),
    )
    cc.add_leaf(group, "overdue", "sent orders past expected return", overdue, as_of=True)
    due = cc.table_handler(
        lambda store, args: sor.standards_due_for_recalibration(
            store, as_of=cc.as_of_text(args), within_days=args.within_days or 90
        ),
        cc.cols("standard_code expires_on days_left open_order_code"),
    )
    parser = cc.add_leaf(group, "due", "standards due for recalibration", due, as_of=True)
    parser.add_argument("--within-days", type=int, help="expiry horizon, default 90")
