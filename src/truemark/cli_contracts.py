"""Service contract CLI commands.

Contracts cover instruments on a visit interval; due items can be
turned into jobs in one generate run, and contracts past their
end date expire explicitly rather than silently lapsing.
"""

import argparse
from datetime import date
from fractions import Fraction

from truemark import cli_common as cc
from truemark.contracts import ContractStatus, create_contract, get_contract, list_contracts
from truemark.contracts_generate import due_items, expire_contracts, generate_due_jobs
from truemark.contracts_items import add_item, list_items, transition_contract
from truemark.customers import get_customer
from truemark.money import parse_cents
from truemark.store import Store


def _show(store: Store, args: argparse.Namespace) -> dict[str, object]:
    contract = get_contract(store, args.id)
    items = list_items(store, args.id)
    payload = dict(contract._asdict())
    payload["customer_code"] = get_customer(store, contract.customer_id).code
    payload["items"] = [dict(item._asdict()) for item in items]
    payload["item_count"] = len(items)
    annual = sum(Fraction(item.price_cents * 12, item.interval_months) for item in items)
    payload["annual_value_cents"] = int(annual + Fraction(1, 2))
    payload["next_due_on"] = min((item.next_due_on for item in items), default=None)
    payload["term_days"] = (contract.ends_on - contract.starts_on).days + 1
    payload["overdue_items"] = sum(1 for item in items if item.next_due_on < date.today())
    return payload


def _transition(target: ContractStatus) -> cc.Handler:
    return cc.fields_handler(
        lambda store, args: transition_contract(
            store, actor=args.actor, contract_id=args.id, target=target
        )
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "contract", "periodic service contracts")

    def create(store: Store, args: argparse.Namespace) -> dict[str, object]:
        contract = create_contract(
            store,
            actor=args.actor,
            code=args.code,
            customer_id=args.customer,
            title=args.title,
            starts_on=args.starts_on,
            ends_on=args.ends_on,
            notes=args.notes or "",
        )
        return dict(contract._asdict())

    cc.add_leaf(
        group,
        "create",
        "create a draft contract",
        cc.fields_handler(create),
        actor=True,
        required_ids=("--customer",),
        flags=("--code", "--title", "--starts-on", "--ends-on"),
        optional_flags=("--notes",),
    )
    add = cc.fields_handler(
        lambda store, args: add_item(
            store,
            actor=args.actor,
            contract_id=args.id,
            instrument_id=args.instrument,
            procedure_id=args.procedure,
            interval_months=args.interval_months or 12,
            price_cents=parse_cents("price", args.price) if args.price else None,
            next_due_on=args.next_due_on,
        )
    )
    parser = cc.add_id_leaf(
        group,
        "add-item",
        "cover an instrument",
        add,
        actor=True,
        optional_flags=("--price", "--next-due-on"),
    )
    cc.add_id_arg(parser, "--instrument", required=True)
    cc.add_id_arg(parser, "--procedure")
    parser.add_argument("--interval-months", type=int, help="visit interval, default 12")
    listing = cc.table_handler(
        lambda store, args: list_contracts(store, customer_id=args.customer, status=args.status),
        cc.cols("id code customer_id title starts_on ends_on status"),
    )
    cc.add_leaf(group, "list", "list contracts", listing, status=True, ids=("--customer",))
    cc.add_id_leaf(group, "show", "show a contract with items", cc.fields_handler(_show))
    for name, target in (
        ("activate", ContractStatus.ACTIVE),
        ("suspend", ContractStatus.SUSPENDED),
        ("cancel", ContractStatus.CANCELLED),
    ):
        cc.add_id_leaf(group, name, f"{name} a contract", _transition(target), actor=True)
    due = cc.table_handler(
        lambda store, args: due_items(store, as_of=cc.as_of_text(args)),
        cc.cols("contract_code instrument_code next_due_on days_overdue price_cents"),
    )
    cc.add_leaf(group, "due", "contract items due for a visit", due, as_of=True)
    generate = cc.fields_handler(
        lambda store, args: {
            "created": generate_due_jobs(
                store,
                actor=args.actor,
                as_of=cc.as_of_text(args),
                technician_id=args.technician,
                standard_id=args.standard,
            )
        }
    )
    cc.add_leaf(
        group,
        "generate",
        "create jobs for due items",
        generate,
        actor=True,
        as_of=True,
        ids=("--technician", "--standard"),
    )
    expire = cc.fields_handler(
        lambda store, args: {
            "expired": expire_contracts(store, actor=args.actor, as_of=cc.as_of_text(args))
        }
    )
    cc.add_leaf(group, "expire", "expire contracts past their end", expire, actor=True, as_of=True)
