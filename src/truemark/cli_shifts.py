"""Shift handover CLI commands.

The outgoing lead creates the handover and its open items; only
the incoming lead may acknowledge it. ``shift overdue`` is the
chase list: past shifts nobody acknowledged, plus acknowledged
handovers still carrying open critical items.
"""

import argparse

from truemark import cli_common as cc
from truemark import shifts, shifts_lifecycle, shifts_report


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "shift", "lab shift handover logs")
    create = cc.register_leaves(
        group,
        [
            cc.leaf(
                "create",
                "open a shift handover",
                cc.producer(
                    shifts.create_handover,
                    "actor code branch_id:branch shift_date shift_kind"
                    " outgoing_lead incoming_lead summary? carry_from_id:carry_from",
                ),
                actor=True,
                flags=(
                    "--code",
                    "--shift-date",
                    "--shift-kind",
                    "--outgoing-lead",
                    "--incoming-lead",
                ),
                optional_flags=("--summary",),
                required_ids=("--branch",),
                ids=("--carry-from",),
            ),
            cc.leaf(
                "add-item",
                "add an open item to a handover",
                cc.producer(
                    shifts.add_item,
                    "actor handover_id:id title detail? priority~normal",
                ),
                actor=True,
                flags=("--title",),
                optional_flags=("--detail", "--priority"),
            ),
            cc.leaf(
                "acknowledge",
                "incoming lead acknowledges a handover",
                cc.producer(
                    shifts_lifecycle.acknowledge_handover, "actor handover_id:id acknowledged_on:on"
                ),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "resolve-item",
                "resolve one handover item",
                cc.producer(
                    shifts_lifecycle.resolve_item,
                    "actor item_id:id resolved_on:on resolution:note?",
                ),
                actor=True,
                on=True,
                note=True,
            ),
            cc.leaf(
                "close",
                "close an acknowledged handover",
                cc.producer(shifts_lifecycle.close_handover, "actor handover_id:id closed_on:on"),
                actor=True,
                on=True,
            ),
        ],
        id_scoped=False,
    )
    # add-item/acknowledge/resolve-item/close take a positional id;
    # create does not, so re-registering is avoided by adding the
    # positional to those four parsers after the fact.
    for verb in ("add-item", "acknowledge", "resolve-item", "close"):
        create[verb].add_argument("id", type=int)
    cc.add_show_leaf(group, "show one handover", shifts.get_handover)
    cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list shift handovers",
                lambda store, args: shifts.list_handovers(
                    store, branch_id=args.branch, status=args.status, **cc.page_kwargs(args)
                ),
                "id code branch_id shift_date shift_kind outgoing_lead incoming_lead status",
                paged=True,
                status=True,
                ids=("--branch",),
            ),
            cc.table(
                "overdue",
                "unacknowledged or critical-carrying handovers",
                lambda store, args: shifts_report.overdue_handovers(
                    store, as_of=cc.as_of_text(args)
                ),
                "code branch_code shift_date shift_kind incoming_lead status"
                " days_overdue open_items critical_items",
                as_of=True,
            ),
            cc.table(
                "summary",
                "handover counts per branch",
                lambda store, args: shifts_report.handover_summary(store),
                "branch_code handovers unacknowledged acknowledged closed"
                " open_items carried_items resolved_items",
            ),
        ],
    )
    cc.add_id_table_leaf(
        group,
        "items",
        "open items of one handover",
        lambda store, args: shifts.list_items(store, args.id),
        cc.cols("id position title priority status carried_from_item_id resolved_by"),
    )
