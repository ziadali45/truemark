"""External standard recalibration order CLI commands.

Orders send a standard out to an external lab and record its
return with fresh calibration and expiry dates; overdue orders
and standards approaching expiry are listed for chasing.
"""

import argparse

from truemark import cli_common as cc
from truemark import standard_orders_receive as sor
from truemark.standard_orders import create_order, list_orders


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "standard-order", "external recalibration orders")

    create = cc.producer(
        create_order,
        "actor code standard_id:standard vendor ordered_on expected_on notes? cost_cents:cost$~0",
    )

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
        cc.producer(list_orders, "standard_id:standard status"),
        cc.cols("id code standard_id vendor status ordered_on expected_on cost_cents"),
    )
    cc.add_leaf(
        group, "list", "list recalibration orders", listing, status=True, ids=("--standard",)
    )
    send = cc.fields_handler(cc.producer(sor.send_order, "actor order_id:id sent_on"))
    cc.add_id_leaf(group, "send", "send a standard out", send, actor=True, flags=("--sent-on",))

    receive = cc.producer(
        sor.receive_order,
        "actor order_id:id received_on calibrated_on expires_on traceability_ref",
    )

    cc.add_id_leaf(
        group,
        "receive",
        "receive a recalibrated standard",
        cc.fields_handler(receive),
        actor=True,
        flags=("--received-on", "--calibrated-on", "--expires-on", "--traceability-ref"),
    )
    cancel = cc.fields_handler(cc.producer(sor.cancel_order, "actor order_id:id"))
    cc.add_id_leaf(group, "cancel", "cancel an order", cancel, actor=True)
    overdue = cc.table_handler(
        cc.producer(sor.overdue_orders, "as_of@"),
        cc.cols("order_code standard_code vendor expected_on days_overdue level"),
    )
    cc.add_leaf(group, "overdue", "sent orders past expected return", overdue, as_of=True)
    due = cc.table_handler(
        cc.producer(sor.standards_due_for_recalibration, "as_of@ within_days#~90"),
        cc.cols("standard_code expires_on days_left open_order_code"),
    )
    parser = cc.add_leaf(group, "due", "standards due for recalibration", due, as_of=True)
    parser.add_argument("--within-days", type=int, help="expiry horizon, default 90")
