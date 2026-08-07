"""Service contract CLI commands.

Contracts cover instruments on a visit interval; due items can be
turned into jobs in one generate run, and contracts past their
end date expire explicitly rather than silently lapsing.
"""

import argparse
from datetime import date
from fractions import Fraction

from truemark import cli_common as cc
from truemark import contracts_analytics as analytics
from truemark.contracts import ContractStatus, create_contract, get_contract, list_contracts
from truemark.contracts_generate import (
    due_items,
    expire_contracts_summary,
    generate_due_jobs_summary,
)
from truemark.contracts_items import add_item, list_items, transition_contract
from truemark.customers import get_customer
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
            cc.actor_leaf(
                "add-item",
                "cover an instrument",
                cc.producer(
                    add_item,
                    "actor contract_id:id instrument_id:instrument"
                    " procedure_id:procedure interval_months:interval_months#~12"
                    " price_cents:price$? next_due_on",
                ),
                required_ids=("--instrument",),
                ids=("--procedure",),
                optional_flags=("--price", "--next-due-on"),
            ),
            cc.show_leaf("show", "show a contract with items", _show),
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
                cc.producer(list_contracts, "customer_id:customer status"),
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
                cc.producer(due_items, "as_of@"),
                "contract_code instrument_code next_due_on days_overdue price_cents",
                as_of=True,
            ),
            cc.table(
                "renewal-pipeline",
                "live contracts ending inside a window",
                cc.producer(analytics.renewal_pipeline, "as_of@ within_days#~180"),
                "code customer_id status ends_on days_left items annual_value_cents verdict",
                as_of=True,
                optional_flags=("--within-days",),
            ),
            cc.table(
                "concentration",
                "annual contract value per customer",
                cc.producer(analytics.customer_concentration, ""),
                "customer_id live_contracts items annual_value_cents share_pct nearest_end verdict",
            ),
            cc.table(
                "interval-mix",
                "covered items by visit interval",
                cc.producer(analytics.interval_mix, ""),
                "interval_months items annual_value_cents mean_price_cents verdict",
            ),
            cc.table(
                "due-load",
                "contract items due month by month",
                cc.producer(analytics.due_load, "as_of@ months#~6"),
                "month items_due contracts value_cents overdue_items verdict",
                as_of=True,
                optional_flags=("--months",),
            ),
            cc.table(
                "dormant",
                "active cover never generating visits",
                cc.producer(analytics.dormant_contracts, "as_of@"),
                "code customer_id items never_generated overdue_items annual_value_cents verdict",
                as_of=True,
            ),
        ],
    )
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "generate",
                "create jobs for due items",
                cc.producer(
                    generate_due_jobs_summary,
                    "actor as_of@ technician_id:technician standard_id:standard",
                ),
                actor=True,
                as_of=True,
                ids=("--technician", "--standard"),
            ),
            cc.leaf(
                "expire",
                "expire contracts past their end",
                cc.producer(expire_contracts_summary, "actor as_of@"),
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
            cc.actor_leaf(
                "escalation-retire",
                "retire a price escalation clause",
                cc.producer(retire_clause, "actor clause_id:id"),
            ),
            cc.transition(
                "escalation-apply",
                "apply an escalation clause to a draft price list",
                apply,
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
                cc.producer(list_clauses, "contract_id:contract status"),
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
