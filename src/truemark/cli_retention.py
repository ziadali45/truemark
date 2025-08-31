"""Record retention, legal hold and archive batch CLI commands.

Retention policies set how long each record type is kept; legal
holds block archiving for named records, and archive batches are
assessed, approved and completed as separate steps.
"""

import argparse

from truemark import archive_approval as approval
from truemark import cli_common as cc
from truemark import legal_holds, retention, retention_policy
from truemark.archive_batches import assess_archive
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "retention", "record retention and legal holds")
    report = cc.table_handler(
        lambda store, args: retention.retention_report(
            store, as_of=cc.as_of_text(args), retention_years=args.years or 7
        ),
        cc.cols("record_type total within_retention eligible_for_archive oldest_on"),
    )
    parser = cc.add_leaf(group, "report", "archival eligibility by record type", report, as_of=True)
    parser.add_argument("--years", type=int, help="retention years, default 7")

    def policy(store: Store, args: argparse.Namespace) -> object:
        return retention_policy.set_policy(
            store,
            actor=args.actor,
            record_type=args.record_type,
            retention_years=args.years,
            basis=args.basis,
            on=args.on,
        )

    parser = cc.add_leaf(
        group,
        "policy",
        "set retention policy",
        cc.fields_handler(policy),
        actor=True,
        on=True,
        flags=("--record-type",),
        optional_flags=("--basis",),
    )
    parser.add_argument("--years", type=int, required=True)
    policies = cc.table_handler(
        lambda store, args: retention_policy.list_policies(store),
        cc.cols("record_type retention_years basis updated_on updated_by"),
    )
    cc.add_leaf(group, "policies", "list retention policies", policies)

    def hold(store: Store, args: argparse.Namespace) -> object:
        return legal_holds.place_hold(
            store,
            actor=args.actor,
            code=args.code,
            record_type=args.record_type,
            reason=args.reason,
            placed_on=args.on,
            record_id=args.record,
            customer_id=args.customer,
        )

    cc.add_leaf(
        group,
        "hold",
        "place a legal hold",
        cc.fields_handler(hold),
        actor=True,
        on=True,
        flags=("--code", "--record-type", "--reason"),
        ids=("--record", "--customer"),
    )
    holds = cc.table_handler(
        lambda store, args: legal_holds.list_holds(
            store, status=args.status, record_type=args.record_type, **cc.page_kwargs(args)
        ),
        cc.cols("id code record_type record_id customer_id reason placed_on status"),
    )
    cc.add_leaf(
        group,
        "holds",
        "list legal holds",
        holds,
        status=True,
        paged=True,
        optional_flags=("--record-type",),
    )

    def release(store: Store, args: argparse.Namespace) -> object:
        return legal_holds.release_hold(
            store, actor=args.actor, hold_id=args.id, released_on=args.on, reason=args.reason
        )

    cc.add_id_leaf(
        group,
        "release-hold",
        "release a legal hold",
        cc.fields_handler(release),
        actor=True,
        on=True,
        flags=("--reason",),
    )

    def assess(store: Store, args: argparse.Namespace) -> object:
        return assess_archive(
            store,
            actor=args.actor,
            code=args.code,
            record_type=args.record_type,
            as_of=cc.as_of_text(args),
            retention_years=args.years,
            note=args.note,
        )

    parser = cc.add_leaf(
        group,
        "archive-assess",
        "assess an archive batch",
        cc.fields_handler(assess),
        actor=True,
        as_of=True,
        flags=("--code", "--record-type"),
        optional_flags=("--note",),
    )
    parser.add_argument("--years", type=int)
    batches = cc.table_handler(
        lambda store, args: approval.list_batches(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code record_type as_of retention_years eligible held archived status"),
    )
    cc.add_leaf(group, "archive-batches", "list archive batches", batches, status=True, paged=True)
    approve = cc.fields_handler(
        lambda store, args: approval.approve_batch(store, actor=args.actor, batch_id=args.id)
    )
    cc.add_id_leaf(group, "archive-approve", "approve an archive batch", approve, actor=True)
    reject = cc.fields_handler(
        lambda store, args: approval.reject_batch(store, actor=args.actor, batch_id=args.id)
    )
    cc.add_id_leaf(group, "archive-reject", "reject an archive batch", reject, actor=True)

    def complete(store: Store, args: argparse.Namespace) -> object:
        return approval.complete_batch(
            store, actor=args.actor, batch_id=args.id, completed_on=args.on, archived=args.archived
        )

    cc.add_id_leaf(
        group,
        "archive-complete",
        "complete an archive batch",
        cc.fields_handler(complete),
        actor=True,
        on=True,
        required_ids=("--archived",),
    )
    summary = cc.fields_handler(lambda store, args: approval.archive_summary(store))
    cc.add_leaf(group, "archive-summary", "archive batch and hold totals", summary)
