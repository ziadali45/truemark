"""Customer and technician CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import credit_analytics, credit_holds
from truemark.capacity import set_weekly_capacity
from truemark.cli_common import add_group, producer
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

# Customer and technician creation take the same identity flags.
_CREATE_OPTS = {"actor": True, "flags": ("--code", "--name"), "optional_flags": ("--email",)}


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    customers = add_group(subparsers, "customer", "customer accounts")
    cc.tables(
        customers,
        cc.table(
            "list",
            "list customers",
            producer(list_customers, "active_only limit offset"),
            "id code name email active",
            paged=True,
            active_only=True,
        ),
        cc.table(
            "credit-holds",
            "credit hold history for a customer",
            cc.producer(credit_holds.list_holds, "customer_id:id"),
            "id invoice_id source status reason placed_on released_on release_reason",
            id_scoped=True,
        ),
        cc.table(
            "hold-duration",
            "how long credit holds last by source",
            cc.producer(credit_analytics.hold_duration, "as_of@"),
            "source holds active released median_days_held longest_days_held verdict",
            as_of=True,
        ),
        cc.table(
            "repeat-holds",
            "customers held more than once",
            cc.producer(credit_analytics.repeat_holds, "as_of@ minimum#~2"),
            "customer_id holds active_now total_days_held sources latest_placed_on verdict",
            as_of=True,
            optional_flags=("--minimum",),
        ),
        cc.table(
            "hold-placers",
            "who places credit holds",
            cc.producer(credit_analytics.placer_load, "as_of@"),
            "placed_by holds_placed customers still_active median_days_held verdict",
            as_of=True,
        ),
        cc.table(
            "active-holds",
            "active credit holds by age",
            cc.producer(credit_analytics.active_hold_ageing, "as_of@"),
            "customer_id source placed_on age_days reason verdict",
            as_of=True,
        ),
        cc.table(
            "hold-releases",
            "who releases credit holds",
            cc.producer(credit_analytics.release_profile, ""),
            "released_by releases median_days_held quick_releases verdict",
        ),
    )
    leaves = cc.leaves(
        customers,
        cc.leaf(
            "create",
            "create a customer",
            producer(create_customer, "actor code name email address?"),
            **_CREATE_OPTS,
        ),
        cc.show_leaf("show", "show one customer", producer(get_customer, "customer_id:id")),
        cc.actor_leaf(
            "deactivate",
            "deactivate a customer",
            producer(set_customer_active, "actor customer_id:id active=false"),
        ),
        cc.actor_leaf(
            "activate",
            "activate a customer",
            producer(set_customer_active, "actor customer_id:id active=true"),
        ),
        cc.actor_leaf(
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
        ),
        cc.transition(
            "credit-hold",
            "place a credit hold on a customer",
            producer(
                credit_holds.place_hold,
                "actor customer_id:id reason placed_on:on invoice_id:invoice",
            ),
            flags=("--reason",),
            ids=("--invoice",),
        ),
        cc.transition(
            "credit-hold-release",
            "release a credit hold by hold id",
            producer(credit_holds.release_hold, "actor hold_id:id reason released_on:on force"),
            flags=("--reason",),
        ),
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
    _register_technicians(subparsers)


def _register_technicians(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    technicians = add_group(subparsers, "technician", "laboratory technicians")
    cc.tables(
        technicians,
        cc.table(
            "list",
            "list technicians",
            producer(list_technicians, "active_only limit offset"),
            "id code name competency_level active",
            paged=True,
            active_only=True,
        ),
    )
    create = producer(create_technician, "actor code name competency_level:level email")
    leaves = cc.leaves(
        technicians,
        cc.leaf(
            "create",
            "create a technician",
            create,
            actor=True,
            flags=("--code", "--name"),
            optional_flags=("--email",),
        ),
        cc.show_leaf("show", "show one technician", producer(get_technician, "technician_id:id")),
        cc.actor_leaf(
            "deactivate",
            "deactivate a technician",
            producer(set_technician_active, "actor technician_id:id active=false"),
        ),
        cc.actor_leaf(
            "capacity",
            "set weekly capacity",
            producer(set_weekly_capacity, "actor technician_id:id weekly_capacity_minutes:minutes"),
        ),
    )
    leaves["create"].add_argument("--level", type=int, required=True, help="competency level 1-5")
    leaves["capacity"].add_argument("--minutes", type=int, required=True, help="minutes per week")
