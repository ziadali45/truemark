"""Customer and technician CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import credit_holds
from truemark.capacity import set_weekly_capacity
from truemark.cli_common import (
    add_flags,
    add_group,
    add_id_leaf,
    add_leaf,
    add_list_leaf,
    add_show_leaf,
    fields_handler,
    page_kwargs,
    producer,
    table_handler,
)
from truemark.credit import set_credit_terms
from truemark.customers import (
    create_customer,
    get_customer,
    list_customers,
    set_customer_active,
)
from truemark.money import parse_cents
from truemark.technicians import (
    create_technician,
    get_technician,
    list_technicians,
    set_technician_active,
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    customers = add_group(subparsers, "customer", "customer accounts")
    cc.register_tables(
        customers,
        [
            cc.table(
                "list",
                "list customers",
                lambda store, args: list_customers(
                    store, active_only=args.active_only, **page_kwargs(args)
                ),
                "id code name email active",
                paged=True,
                active_only=True,
            ),
            cc.table(
                "credit-holds",
                "credit hold history for a customer",
                lambda store, args: credit_holds.list_holds(store, args.id),
                "id invoice_id source status reason placed_on released_on release_reason",
                id_scoped=True,
            ),
        ],
    )
    leaves = cc.register_leaves(
        customers,
        [
            cc.leaf(
                "create",
                "create a customer",
                lambda store, args: create_customer(
                    store,
                    actor=args.actor,
                    code=args.code,
                    name=args.name,
                    email=args.email,
                    address=args.address or "",
                ),
                actor=True,
                flags=("--code", "--name"),
                optional_flags=("--email",),
            ),
            cc.leaf(
                "show",
                "show one customer",
                lambda store, args: get_customer(store, args.id),
                id_scoped=True,
            ),
            cc.leaf(
                "deactivate",
                "deactivate a customer",
                lambda store, args: set_customer_active(
                    store, actor=args.actor, customer_id=args.id, active=False
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "activate",
                "activate a customer",
                lambda store, args: set_customer_active(
                    store, actor=args.actor, customer_id=args.id, active=True
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "credit-terms",
                "set credit limit and terms",
                lambda store, args: set_credit_terms(
                    store,
                    actor=args.actor,
                    customer_id=args.id,
                    credit_limit_cents=(
                        None if args.no_limit else parse_cents("credit_limit", args.credit_limit)
                    ),
                    payment_terms_days=args.terms_days,
                ),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "credit-hold",
                "place a credit hold on a customer",
                producer(
                    credit_holds.place_hold,
                    "actor customer_id:id reason placed_on:on invoice_id:invoice",
                ),
                actor=True,
                on=True,
                id_scoped=True,
                flags=("--reason",),
                ids=("--invoice",),
            ),
            cc.leaf(
                "credit-hold-release",
                "release a credit hold by hold id",
                producer(credit_holds.release_hold, "actor hold_id:id reason released_on:on force"),
                actor=True,
                on=True,
                id_scoped=True,
                flags=("--reason",),
            ),
        ],
    )
    leaves["create"].add_argument("--address", help="postal address for shipping labels")
    leaves["credit-terms"].add_argument("--credit-limit", help="amount, e.g. 5000.00")
    leaves["credit-terms"].add_argument(
        "--no-limit", action="store_true", help="remove the credit limit"
    )
    leaves["credit-terms"].add_argument("--terms-days", type=int, default=30)
    leaves["credit-hold-release"].add_argument(
        "--force", action="store_true", help="override a level-4 qualification"
    )

    technicians = add_group(subparsers, "technician", "laboratory technicians")
    create_tech = fields_handler(
        lambda store, args: create_technician(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            competency_level=args.level,
            email=args.email,
        )
    )
    parser = add_leaf(technicians, "create", "create a technician", create_tech, actor=True)
    add_flags(parser, ("--code", "--name"), ("--email",))
    parser.add_argument("--level", type=int, required=True, help="competency level 1-5")
    tech_listing = table_handler(
        lambda store, args: list_technicians(
            store, active_only=args.active_only, **page_kwargs(args)
        ),
        ["id", "code", "name", "competency_level", "active"],
    )
    add_list_leaf(technicians, "list technicians", tech_listing, active_only=True)
    add_show_leaf(technicians, "show one technician", get_technician)
    deactivate = fields_handler(
        lambda store, args: set_technician_active(
            store, actor=args.actor, technician_id=args.id, active=False
        )
    )
    add_id_leaf(technicians, "deactivate", "deactivate a technician", deactivate, actor=True)
    capacity = fields_handler(
        lambda store, args: set_weekly_capacity(
            store,
            actor=args.actor,
            technician_id=args.id,
            weekly_capacity_minutes=args.minutes,
        )
    )
    parser = add_id_leaf(technicians, "capacity", "set weekly capacity", capacity, actor=True)
    parser.add_argument("--minutes", type=int, required=True, help="minutes per week")
