"""Subcontracting CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import subcontract
from truemark.supplier_approval import evaluations_due, supplier_standing
from truemark.supplier_evaluate import evaluate_supplier
from truemark.supplier_evaluation import list_evaluations

_EVALUATE = (
    "actor code subcontractor_id:lab evaluated_on:on period_start period_end "
    "quality_score:quality turnaround_score:turnaround "
    "communication_score:communication price_score:price findings conditions"
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "subcontract", "subcontracted calibration")
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "add-lab",
                "register a subcontractor",
                cc.producer(subcontract.create_subcontractor, "actor code name accreditation?"),
                actor=True,
                flags=("--code", "--name"),
                optional_flags=("--accreditation",),
            ),
            cc.leaf(
                "send",
                "send a job to a subcontractor",
                cc.producer(
                    subcontract.send_job,
                    "actor code job_id:job subcontractor_id:lab sent_on:on promised_on",
                ),
                actor=True,
                on=True,
                flags=("--code",),
                required_ids=("--job", "--lab"),
                optional_flags=("--promised-on",),
            ),
            cc.leaf(
                "return",
                "record a subcontract return",
                cc.producer(
                    subcontract.return_order,
                    "actor order_id:id returned_on:on result certificate_ref",
                ),
                actor=True,
                on=True,
                id_scoped=True,
                flags=("--result", "--certificate-ref"),
            ),
            cc.leaf(
                "evaluate",
                "evaluate a subcontractor",
                cc.producer(evaluate_supplier, _EVALUATE),
                actor=True,
                on=True,
                flags=("--code", "--period-start", "--period-end"),
                required_ids=("--lab",),
                optional_flags=("--findings", "--conditions"),
            ),
        ],
    )
    for flag in ("--quality", "--turnaround", "--communication", "--price"):
        leaves["evaluate"].add_argument(flag, type=int, required=True)
    cc.add_listing_leaf(
        group,
        "list subcontract orders",
        lambda store, args: subcontract.list_orders(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code job_id subcontractor_id sent_on promised_on returned_on result status"),
        ("--status",),
    )
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "labs",
                "list subcontractors",
                lambda store, args: subcontract.list_subcontractors(store),
                "id code name accreditation active",
            ),
            cc.table(
                "overdue",
                "subcontract orders past promise",
                lambda store, args: subcontract.overdue_orders(store, as_of=cc.as_of_text(args)),
                "id code job_id sent_on promised_on status",
                as_of=True,
            ),
            cc.table(
                "evaluations",
                "list supplier evaluations",
                lambda store, args: list_evaluations(
                    store, subcontractor_id=args.lab, outcome=args.status, **cc.page_kwargs(args)
                ),
                "id code subcontractor_id evaluated_on overall_score outcome "
                "orders_considered late_orders failed_orders next_evaluation_on",
                status=True,
                paged=True,
            ),
            cc.table(
                "standing",
                "supplier approval standing",
                lambda store, args: supplier_standing(store, as_of=cc.as_of_date(args)),
                "subcontractor_code status approved_until expired evaluations "
                "last_outcome last_evaluated_on conditions",
                as_of=True,
            ),
            cc.table(
                "evaluations-due",
                "supplier evaluations due soon",
                lambda store, args: evaluations_due(
                    store, as_of=cc.as_of_date(args), within_days=args.within_days
                ),
                "subcontractor_code status approved_until expired evaluations last_outcome",
                as_of=True,
                within_days=60,
            ),
        ],
    )
    cc.add_id_arg(tables["evaluations"], "--lab")
