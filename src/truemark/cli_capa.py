"""Corrective and preventive action CLI commands.

Actions link to an audit finding, a nonconformance, or both;
completion and independent verification are separate steps.
"""

import argparse

from truemark import audit_report, capa_actions, capa_verify
from truemark import cli_common as cc
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "capa", "corrective and preventive actions")

    def create(store: Store, args: argparse.Namespace) -> object:
        return capa_actions.create_action(
            store,
            actor=args.actor,
            code=args.code,
            kind=args.kind,
            description=args.description,
            owner=args.owner,
            due_on=args.due_on,
            finding_id=args.finding,
            nonconformance_id=args.nonconformance,
        )

    parser = cc.add_create_leaf(
        group,
        "open a CAPA action",
        create,
        ("--code", "--kind", "--description", "--owner", "--due-on"),
    )
    cc.add_id_arg(parser, "--finding")
    cc.add_id_arg(parser, "--nonconformance")
    cc.add_listing_leaf(
        group,
        "list CAPA actions",
        lambda store, args: capa_actions.list_actions(
            store, status=args.status, owner=args.owner, **cc.page_kwargs(args)
        ),
        ["id", "code", "kind", "owner", "due_on", "status", "description"],
        ("--status", "--owner"),
    )
    cc.add_transition_leaf(
        group,
        "complete",
        "complete a CAPA action",
        lambda store, args: capa_actions.complete_action(
            store, actor=args.actor, action_id=args.id, completed_on=args.on, note=args.note or ""
        ),
        note=True,
    )
    cc.add_transition_leaf(
        group,
        "verify",
        "verify a CAPA action",
        lambda store, args: capa_verify.verify_action(
            store, actor=args.actor, action_id=args.id, verified_on=args.on, note=args.note or ""
        ),
        note=True,
    )
    overdue = cc.table_handler(
        lambda store, args: audit_report.overdue_capa(store, as_of=cc.as_of_text(args)),
        ["code", "kind", "owner", "due_on", "days_overdue", "finding_code", "status"],
    )
    parser = cc.add_leaf(group, "overdue", "overdue CAPA actions", overdue)
    cc.add_as_of(parser)
