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
from truemark.price_escalation import (
    apply_escalation,
    create_clause,
    list_clauses,
    preview_escalation,
    retire_clause,
)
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
    create = cc.producer(
        create_contract, "actor code customer_id:customer title starts_on ends_on notes?"
    )
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "create",
                "create a draft contract",
                create,
                actor=True,
                required_ids=("--customer",),
                flags=("--code", "--title", "--starts-on", "--ends-on"),
                optional_flags=("--notes",),
            ),
            cc.leaf(
                "add-item",
                "cover an instrument",
                lambda store, args: add_item(
                    store,
                    actor=args.actor,
                    contract_id=args.id,
                    instrument_id=args.instrument,
                    procedure_id=args.procedure,
                    interval_months=args.interval_months or 12,
                    price_cents=parse_cents("price", args.price) if args.price else None,
                    next_due_on=args.next_due_on,
                ),
                actor=True,
                id_scoped=True,
                required_ids=("--instrument",),
                ids=("--procedure",),
                optional_flags=("--price", "--next-due-on"),
            ),
            cc.leaf("show", "show a contract with items", _show, id_scoped=True),
        ],
    )
    leaves["add-item"].add_argument(
        "--interval-months", type=int, help="visit interval, default 12"
    )
    cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list contracts",
                lambda store, args: list_contracts(
                    store, customer_id=args.customer, status=args.status
                ),
                "id code customer_id title starts_on ends_on status",
                status=True,
                ids=("--customer",),
            )
        ],
    )
    for name, target in (
        ("activate", ContractStatus.ACTIVE),
        ("suspend", ContractStatus.SUSPENDED),
        ("cancel", ContractStatus.CANCELLED),
    ):
        cc.add_id_leaf(group, name, f"{name} a contract", _transition(target), actor=True)
    cc.register_tables(
        group,
        [
            cc.table(
                "due",
                "contract items due for a visit",
                lambda store, args: due_items(store, as_of=cc.as_of_text(args)),
                "contract_code instrument_code next_due_on days_overdue price_cents",
                as_of=True,
            )
        ],
    )
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "generate",
                "create jobs for due items",
                lambda store, args: {
                    "created": generate_due_jobs(
                        store,
                        actor=args.actor,
                        as_of=cc.as_of_text(args),
                        technician_id=args.technician,
                        standard_id=args.standard,
                    )
                },
                actor=True,
                as_of=True,
                ids=("--technician", "--standard"),
            ),
            cc.leaf(
                "expire",
                "expire contracts past their end",
                lambda store, args: {
                    "expired": expire_contracts(store, actor=args.actor, as_of=cc.as_of_text(args))
                },
                actor=True,
                as_of=True,
            ),
        ],
    )
    clause = cc.producer(
        create_clause,
        "actor code contract_id:contract index_name percent cap_percent effective_on:on note",
    )
    preview = cc.producer(preview_escalation, "clause_id:id price_list_id:price_list")
    apply = cc.producer(
        apply_escalation, "actor clause_id:id price_list_id:price_list applied_on:on"
    )
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "escalation-create",
                "record a price escalation clause on a contract",
                clause,
                actor=True,
                on=True,
                required_ids=("--contract",),
                flags=("--code", "--index-name", "--percent"),
                optional_flags=("--cap-percent", "--note"),
            ),
            cc.leaf(
                "escalation-retire",
                "retire a price escalation clause",
                cc.producer(retire_clause, "actor clause_id:id"),
                actor=True,
                id_scoped=True,
            ),
            cc.leaf(
                "escalation-apply",
                "apply an escalation clause to a draft price list",
                apply,
                actor=True,
                on=True,
                id_scoped=True,
                required_ids=("--price-list",),
            ),
        ],
    )
    cc.register_tables(
        group,
        [
            cc.table(
                "escalation-list",
                "list price escalation clauses",
                lambda store, args: list_clauses(
                    store, contract_id=args.contract, status=args.status
                ),
                "id code contract_id index_name percent cap_percent effective_on status",
                status=True,
                ids=("--contract",),
            ),
            cc.table(
                "escalation-preview",
                "preview escalated prices without changing the list",
                preview,
                "procedure_id old_price_cents new_price_cents applied_percent capped",
                id_scoped=True,
                required_ids=("--price-list",),
            ),
        ],
    )
