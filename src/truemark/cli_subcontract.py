"""Subcontracting CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import subcontract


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
        [
            "id",
            "code",
            "job_id",
            "subcontractor_id",
            "sent_on",
            "promised_on",
            "returned_on",
            "result",
            "status",
        ],
        ("--status",),
    )
    overdue = cc.table_handler(
        lambda store, args: subcontract.overdue_orders(store, as_of=cc.as_of_text(args)),
        ["id", "code", "job_id", "sent_on", "promised_on", "status"],
    )
    parser = cc.add_leaf(group, "overdue", "subcontract orders past promise", overdue)
    cc.add_as_of(parser)
