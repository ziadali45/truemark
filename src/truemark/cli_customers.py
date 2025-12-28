"""Customer and technician CLI commands."""

import argparse

from truemark import credit_holds
from truemark.capacity import set_weekly_capacity
from truemark.cli_common import (
    Handler,
    add_flags,
    add_group,
    add_id_leaf,
    add_id_table_leaf,
    add_leaf,
    add_list_leaf,
    add_show_leaf,
    cols,
    fields_handler,
    page_kwargs,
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


def _customer_set_active(active: bool) -> Handler:
    return fields_handler(
        lambda store, args: set_customer_active(
            store, actor=args.actor, customer_id=args.id, active=active
        )
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    customers = add_group(subparsers, "customer", "customer accounts")
    create = fields_handler(
        lambda store, args: create_customer(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            email=args.email,
            address=args.address or "",
        )
    )
    parser = add_leaf(customers, "create", "create a customer", create, actor=True)
    add_flags(parser, ("--code", "--name"), ("--email",))
    parser.add_argument("--address", help="postal address for shipping labels")
    listing = table_handler(
        lambda store, args: list_customers(
            store, active_only=args.active_only, **page_kwargs(args)
        ),
        ["id", "code", "name", "email", "active"],
    )
    add_list_leaf(customers, "list customers", listing, active_only=True)
    add_show_leaf(customers, "show one customer", get_customer)
    add_id_leaf(
        customers, "deactivate", "deactivate a customer", _customer_set_active(False), actor=True
    )
    add_id_leaf(
        customers, "activate", "activate a customer", _customer_set_active(True), actor=True
    )
    credit = fields_handler(
        lambda store, args: set_credit_terms(
            store,
            actor=args.actor,
            customer_id=args.id,
            credit_limit_cents=(
                None if args.no_limit else parse_cents("credit_limit", args.credit_limit)
            ),
            payment_terms_days=args.terms_days,
        )
    )
    parser = add_id_leaf(
        customers, "credit-terms", "set credit limit and terms", credit, actor=True
    )
    parser.add_argument("--credit-limit", help="amount, e.g. 5000.00")
    parser.add_argument("--no-limit", action="store_true", help="remove the credit limit")
    parser.add_argument("--terms-days", type=int, default=30)
    hold = fields_handler(
        lambda store, args: credit_holds.place_hold(
            store,
            actor=args.actor,
            customer_id=args.id,
            reason=args.reason,
            placed_on=args.on,
            invoice_id=args.invoice,
        )
    )
    add_id_leaf(
        customers,
        "credit-hold",
        "place a credit hold on a customer",
        hold,
        actor=True,
        on=True,
        flags=("--reason",),
        ids=("--invoice",),
    )
    release = fields_handler(
        lambda store, args: credit_holds.release_hold(
            store,
            actor=args.actor,
            hold_id=args.id,
            reason=args.reason,
            released_on=args.on,
            force=args.force,
        )
    )
    parser = add_id_leaf(
        customers,
        "credit-hold-release",
        "release a credit hold by hold id",
        release,
        actor=True,
        on=True,
        flags=("--reason",),
    )
    parser.add_argument("--force", action="store_true", help="override a level-4 qualification")
    add_id_table_leaf(
        customers,
        "credit-holds",
        "credit hold history for a customer",
        lambda store, args: credit_holds.list_holds(store, args.id),
        cols("id invoice_id source status reason placed_on released_on release_reason"),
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
