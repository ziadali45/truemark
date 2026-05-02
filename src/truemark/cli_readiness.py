"""Audit readiness CLI commands.

Open a checklist when the assessment date is known, not when
the assessor's train is booked: the seeded items are the
evidence list, and `readiness blockers` is the agenda for
every preparation meeting until it is empty. Complete items
with the evidence name an assessor can ask for — a register
revision, a certificate number, a minutes date — never with
"done". Waive only optional items, with the reason the
assessor will read. Close with `readiness close` only when
the blockers list is empty; the command refuses otherwise,
so a ready claim always matches the evidence on file.
"""

import argparse

from truemark import cli_common as cc
from truemark import readiness, readiness_report

_OPEN_SPEC = "actor code accrediting_body owner opened_on audit_on note?"
_COMPLETE_SPEC = "actor readiness_id:id item_key checked_on:on evidence"
_WAIVE_SPEC = "actor readiness_id:id item_key reason checked_on:on"
_CLOSE_SPEC = "actor readiness_id:id closed_on:on note"
_ID_SPEC = "readiness_id:id"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "readiness", "accreditation audit readiness")
    cc.leaves(
        group,
        cc.leaf(
            "open",
            "open a readiness checklist for an assessment visit",
            cc.producer(readiness.open_readiness, _OPEN_SPEC),
            actor=True,
            flags=("--code", "--accrediting-body", "--owner", "--opened-on", "--audit-on"),
            optional_flags=("--note",),
        ),
        cc.actor_leaf(
            "complete",
            "complete one checklist item with named evidence",
            cc.producer(readiness.complete_item, _COMPLETE_SPEC),
            on=True,
            flags=("--item-key", "--evidence"),
        ),
        cc.actor_leaf(
            "waive",
            "waive an optional checklist item with a reason",
            cc.producer(readiness.waive_item, _WAIVE_SPEC),
            on=True,
            flags=("--item-key", "--reason"),
        ),
        cc.transition(
            "close",
            "close a checklist as ready",
            cc.producer(readiness.close_readiness, _CLOSE_SPEC),
            flags=("--note",),
        ),
        cc.transition(
            "cancel",
            "cancel a checklist with a reason",
            cc.producer(readiness.cancel_readiness, _CLOSE_SPEC),
            flags=("--note",),
        ),
        cc.show_leaf(
            "show",
            "show one readiness checklist",
            cc.producer(readiness.get_readiness, _ID_SPEC),
        ),
        cc.show_leaf(
            "score",
            "required-evidence completion score and blockers",
            cc.producer(readiness.readiness_score, _ID_SPEC),
        ),
        cc.leaf(
            "summary",
            "readiness totals across the register",
            lambda store, args: readiness_report.readiness_summary(
                store, as_of=cc.as_of_text(args)
            ),
            as_of=True,
        ),
    )
    cc.tables(
        group,
        cc.table(
            "list",
            "list readiness checklists by audit date",
            lambda store, args: readiness.list_readiness(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            "id code accrediting_body owner status audit_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "items",
            "checklist items in seeded order",
            lambda store, args: readiness.list_items(store, args.id),
            "item_key category title required status evidence checked_by checked_on",
            id_scoped=True,
        ),
        cc.table(
            "blockers",
            "pending required items blocking readiness",
            lambda store, args: readiness.blockers(store, args.id),
            "item_key category title status",
            id_scoped=True,
        ),
        cc.table(
            "overdue",
            "open checklists past their audit date",
            lambda store, args: readiness_report.overdue_readiness(
                store, as_of=cc.as_of_text(args)
            ),
            "readiness_id code accrediting_body owner audit_on days_overdue"
            " pending_required score_pct",
            as_of=True,
        ),
        cc.table(
            "owners",
            "open preparation load by owner",
            lambda store, args: readiness_report.owner_workload(store),
            "owner open_checklists pending_required next_audit_on",
        ),
        cc.table(
            "categories",
            "pending required items by evidence category",
            lambda store, args: readiness_report.category_blockers(store),
            "category pending_required checklists_blocked",
        ),
    )
