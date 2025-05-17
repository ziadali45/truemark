"""Subcontracting CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import subcontract
from truemark.supplier_approval import evaluations_due, supplier_standing
from truemark.supplier_evaluate import evaluate_supplier
from truemark.supplier_evaluation import list_evaluations


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "subcontract", "subcontracted calibration")
    create = cc.fields_handler(
        lambda store, args: subcontract.create_subcontractor(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            accreditation=args.accreditation or "",
        )
    )
    parser = cc.add_leaf(group, "add-lab", "register a subcontractor", create, actor=True)
    cc.add_flags(parser, ("--code", "--name"))
    parser.add_argument("--accreditation")
    labs = cc.table_handler(
        lambda store, args: subcontract.list_subcontractors(store),
        ["id", "code", "name", "accreditation", "active"],
    )
    cc.add_leaf(group, "labs", "list subcontractors", labs)
    send = cc.fields_handler(
        lambda store, args: subcontract.send_job(
            store,
            actor=args.actor,
            code=args.code,
            job_id=args.job,
            subcontractor_id=args.lab,
            sent_on=args.on,
            promised_on=args.promised_on,
        )
    )
    parser = cc.add_leaf(group, "send", "send a job to a subcontractor", send, actor=True)
    cc.add_flags(parser, ("--code",))
    cc.add_id_arg(parser, "--job", required=True)
    cc.add_id_arg(parser, "--lab", required=True)
    cc.add_on(parser)
    parser.add_argument("--promised-on")
    returned = cc.fields_handler(
        lambda store, args: subcontract.return_order(
            store,
            actor=args.actor,
            order_id=args.id,
            returned_on=args.on,
            result=args.result,
            certificate_ref=args.certificate_ref,
        )
    )
    parser = cc.add_id_leaf(group, "return", "record a subcontract return", returned, actor=True)
    cc.add_on(parser)
    cc.add_flags(parser, ("--result", "--certificate-ref"))
    parser = cc.add_listing_leaf(
        group,
        "list subcontract orders",
        lambda store, args: subcontract.list_orders(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code job_id subcontractor_id sent_on promised_on returned_on result status"),
        ("--status",),
    )
    overdue = cc.table_handler(
        lambda store, args: subcontract.overdue_orders(store, as_of=cc.as_of_text(args)),
        ["id", "code", "job_id", "sent_on", "promised_on", "status"],
    )
    parser = cc.add_leaf(group, "overdue", "subcontract orders past promise", overdue)
    cc.add_as_of(parser)
    evaluate = cc.fields_handler(
        lambda store, args: evaluate_supplier(
            store,
            actor=args.actor,
            code=args.code,
            subcontractor_id=args.lab,
            evaluated_on=args.on,
            period_start=args.period_start,
            period_end=args.period_end,
            quality_score=args.quality,
            turnaround_score=args.turnaround,
            communication_score=args.communication,
            price_score=args.price,
            findings=args.findings,
            conditions=args.conditions,
        )
    )
    parser = cc.add_leaf(group, "evaluate", "evaluate a subcontractor", evaluate, actor=True)
    cc.add_flags(parser, ("--code", "--period-start", "--period-end"))
    cc.add_id_arg(parser, "--lab", required=True)
    for flag in ("--quality", "--turnaround", "--communication", "--price"):
        parser.add_argument(flag, type=int, required=True)
    parser.add_argument("--findings")
    parser.add_argument("--conditions")
    cc.add_on(parser)
    evaluations = cc.table_handler(
        lambda store, args: list_evaluations(
            store, subcontractor_id=args.lab, outcome=args.status, **cc.page_kwargs(args)
        ),
        cc.cols(
            "id code subcontractor_id evaluated_on overall_score outcome "
            "orders_considered late_orders failed_orders next_evaluation_on"
        ),
    )
    parser = cc.add_leaf(group, "evaluations", "list supplier evaluations", evaluations)
    cc.add_id_arg(parser, "--lab")
    cc.add_status_filter(parser)
    cc.add_pagination(parser)
    standing = cc.table_handler(
        lambda store, args: supplier_standing(store, as_of=cc.as_of_date(args)),
        cc.cols(
            "subcontractor_code status approved_until expired evaluations "
            "last_outcome last_evaluated_on conditions"
        ),
    )
    parser = cc.add_leaf(group, "standing", "supplier approval standing", standing)
    cc.add_as_of(parser)
    due = cc.table_handler(
        lambda store, args: evaluations_due(
            store, as_of=cc.as_of_date(args), within_days=args.within_days
        ),
        cc.cols("subcontractor_code status approved_until expired evaluations last_outcome"),
    )
    parser = cc.add_leaf(group, "evaluations-due", "supplier evaluations due soon", due)
    cc.add_as_of(parser)
    cc.add_within_days(parser, default=60)
