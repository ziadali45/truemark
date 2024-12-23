"""Service contract CLI commands."""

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


def _as_of(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--as-of", help="YYYY-MM-DD (default today)")


def _as_of_value(args: argparse.Namespace) -> str:
    return str(args.as_of or date.today().isoformat())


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

    create_handler = cc.fields_handler(create)
    parser = cc.add_leaf(group, "create", "create a draft contract", create_handler, actor=True)
    for flag in ("--code", "--title", "--starts-on", "--ends-on"):
        parser.add_argument(flag, required=True)
    parser.add_argument("--customer", type=int, required=True)
    parser.add_argument("--notes")
    add = cc.fields_handler(
        lambda store, args: add_item(
            store,
            actor=args.actor,
            contract_id=args.id,
            instrument_id=args.instrument,
            procedure_id=args.procedure,
            interval_months=args.interval_months,
            price_cents=parse_cents("price", args.price) if args.price else None,
            next_due_on=args.next_due_on,
        )
    )
    parser = cc.add_id_leaf(group, "add-item", "cover an instrument", add, actor=True)
    parser.add_argument("--instrument", type=int, required=True)
    for flag, default in (("--procedure", None), ("--interval-months", 12)):
        parser.add_argument(flag, type=int, default=default)
    parser.add_argument("--price", help="price per visit, e.g. 90.00")
    parser.add_argument("--next-due-on")
    listing = cc.table_handler(
        lambda store, args: list_contracts(store, customer_id=args.customer, status=args.status),
        ["id", "code", "customer_id", "title", "starts_on", "ends_on", "status"],
    )
    parser = cc.add_leaf(group, "list", "list contracts", listing)
    parser.add_argument("--customer", type=int)
    parser.add_argument("--status")
    cc.add_id_leaf(group, "show", "show a contract with items", cc.fields_handler(_show))
    for name, target in (
        ("activate", ContractStatus.ACTIVE),
        ("suspend", ContractStatus.SUSPENDED),
        ("cancel", ContractStatus.CANCELLED),
    ):
        cc.add_id_leaf(group, name, f"{name} a contract", _transition(target), actor=True)
    due = cc.table_handler(
        lambda store, args: due_items(store, as_of=_as_of_value(args)),
        ["contract_code", "instrument_code", "next_due_on", "days_overdue", "price_cents"],
    )
    parser = cc.add_leaf(group, "due", "contract items due for a visit", due)
    _as_of(parser)
    generate = cc.fields_handler(
        lambda store, args: {
            "created": generate_due_jobs(
                store,
                actor=args.actor,
                as_of=_as_of_value(args),
                technician_id=args.technician,
                standard_id=args.standard,
            )
        }
    )
    parser = cc.add_leaf(group, "generate", "create jobs for due items", generate, actor=True)
    _as_of(parser)
    parser.add_argument("--technician", type=int)
    parser.add_argument("--standard", type=int)
    expire = cc.fields_handler(
        lambda store, args: {
            "expired": expire_contracts(store, actor=args.actor, as_of=_as_of_value(args))
        }
    )
    parser = cc.add_leaf(group, "expire", "expire contracts past their end", expire, actor=True)
    _as_of(parser)
