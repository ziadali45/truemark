"""Customer and technician CLI commands."""

import argparse

from truemark.cli_common import Handler, add_group, add_leaf, fields_outcome, table_outcome
from truemark.customers import (
    create_customer,
    get_customer,
    list_customers,
    set_customer_active,
)
from truemark.store import Store
from truemark.technicians import (
    create_technician,
    get_technician,
    list_technicians,
    set_technician_active,
)


def _customer_create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        create_customer(store, actor=args.actor, code=args.code, name=args.name, email=args.email)
    )


def _customer_list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        list_customers(store, active_only=args.active_only),
        ["id", "code", "name", "email", "active"],
    )


def _customer_show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(get_customer(store, args.id))


def _customer_set_active(active: bool) -> Handler:
    def handler(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        return fields_outcome(
            set_customer_active(store, actor=args.actor, customer_id=args.id, active=active)
        )

    return handler


def _technician_create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        create_technician(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            competency_level=args.level,
            email=args.email,
        )
    )


def _technician_list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return table_outcome(
        list_technicians(store, active_only=args.active_only),
        ["id", "code", "name", "competency_level", "active"],
    )


def _technician_show(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(get_technician(store, args.id))


def _technician_deactivate(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(
        set_technician_active(store, actor=args.actor, technician_id=args.id, active=False)
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    customers = add_group(subparsers, "customer", "customer accounts")
    parser = add_leaf(customers, "create", "create a customer", _customer_create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--email")
    parser = add_leaf(customers, "list", "list customers", _customer_list)
    parser.add_argument("--active-only", action="store_true")
    parser = add_leaf(customers, "show", "show one customer", _customer_show)
    parser.add_argument("id", type=int)
    parser = add_leaf(
        customers, "deactivate", "deactivate a customer", _customer_set_active(False), actor=True
    )
    parser.add_argument("id", type=int)
    parser = add_leaf(
        customers, "activate", "activate a customer", _customer_set_active(True), actor=True
    )
    parser.add_argument("id", type=int)

    technicians = add_group(subparsers, "technician", "laboratory technicians")
    parser = add_leaf(technicians, "create", "create a technician", _technician_create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--level", type=int, required=True, help="competency level 1-5")
    parser.add_argument("--email")
    parser = add_leaf(technicians, "list", "list technicians", _technician_list)
    parser.add_argument("--active-only", action="store_true")
    parser = add_leaf(technicians, "show", "show one technician", _technician_show)
    parser.add_argument("id", type=int)
    parser = add_leaf(
        technicians, "deactivate", "deactivate a technician", _technician_deactivate, actor=True
    )
    parser.add_argument("id", type=int)
