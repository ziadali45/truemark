"""Record retention, legal hold and archive batch CLI commands.

Retention policies set how long each record type is kept; legal
holds block archiving for named records, and archive batches are
assessed, approved and completed as separate steps.
"""

import argparse

from truemark import archive_approval as approval
from truemark import archive_drills as drills
from truemark import cli_common as cc
from truemark import legal_holds, retention, retention_policy
from truemark.archive_batches import assess_archive
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "retention", "record retention and legal holds")
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "report",
                "archival eligibility by record type",
                lambda store, args: retention.retention_report(
                    store, as_of=cc.as_of_text(args), retention_years=args.years or 7
                ),
                "record_type total within_retention eligible_for_archive oldest_on",
                as_of=True,
            ),
            cc.table(
                "policies",
                "list retention policies",
                lambda store, args: retention_policy.list_policies(store),
                "record_type retention_years basis updated_on updated_by",
            ),
            cc.table(
                "holds",
                "list legal holds",
                lambda store, args: legal_holds.list_holds(
                    store, status=args.status, record_type=args.record_type, **cc.page_kwargs(args)
                ),
                "id code record_type record_id customer_id reason placed_on status",
                status=True,
                paged=True,
                optional_flags=("--record-type",),
            ),
        ],
    )
    tables["report"].add_argument("--years", type=int, help="retention years, default 7")
    leaves = cc.register_leaves(
        group,
        [
            cc.leaf(
                "policy",
                "set retention policy",
                cc.producer(
                    retention_policy.set_policy,
                    "actor record_type retention_years:years basis? on",
                ),
                actor=True,
                on=True,
                flags=("--record-type",),
                optional_flags=("--basis",),
            ),
            cc.leaf(
                "hold",
                "place a legal hold",
                cc.producer(
                    legal_holds.place_hold,
                    "actor code record_type reason placed_on:on"
                    " record_id:record customer_id:customer",
                ),
                actor=True,
                on=True,
                flags=("--code", "--record-type", "--reason"),
                ids=("--record", "--customer"),
            ),
        ],
    )
    leaves["policy"].add_argument("--years", type=int, required=True)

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
    search = cc.table_handler(
        lambda store, args: drills.search_archive(
            store,
            query=args.query,
            status=args.status,
            record_type=args.record_type,
            **cc.page_kwargs(args),
        ),
        cc.cols("id code record_type as_of eligible held archived status note"),
    )
    cc.add_leaf(
        group,
        "archive-search",
        "search archive batches by text, status or record type",
        search,
        status=True,
        paged=True,
        optional_flags=("--query", "--record-type"),
    )

    def schedule(store: Store, args: argparse.Namespace) -> object:
        return drills.schedule_drill(
            store,
            actor=args.actor,
            code=args.code,
            batch_id=args.batch,
            scope=args.scope,
            scheduled_on=args.on,
            due_on=args.due_on,
            note=args.note,
        )

    cc.add_leaf(
        group,
        "drill-schedule",
        "schedule a restore drill for a completed batch",
        cc.fields_handler(schedule),
        actor=True,
        on=True,
        note=True,
        flags=("--code", "--scope", "--due-on"),
        required_ids=("--batch",),
    )

    def complete_drill(store: Store, args: argparse.Namespace) -> object:
        return drills.complete_drill(
            store,
            actor=args.actor,
            drill_id=args.id,
            performed_on=args.on,
            duration_minutes=args.duration_minutes,
            records_checked=args.records_checked,
            checksum_verified=args.checksum_verified,
            failures=args.failures,
            failure_detail=args.failure_detail,
        )

    parser = cc.add_id_leaf(
        group,
        "drill-complete",
        "record a performed restore drill",
        cc.fields_handler(complete_drill),
        actor=True,
        on=True,
        optional_flags=("--failure-detail",),
        required_ids=("--duration-minutes", "--records-checked"),
    )
    parser.add_argument("--checksum-verified", action="store_true")
    parser.add_argument("--failures", type=int, default=0)
    cancel = cc.fields_handler(
        lambda store, args: drills.cancel_drill(store, actor=args.actor, drill_id=args.id)
    )
    cc.add_id_leaf(group, "drill-cancel", "cancel a scheduled drill", cancel, actor=True)
    listing = cc.table_handler(
        lambda store, args: drills.list_drills(
            store, batch_id=args.batch, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code batch_id scope status due_on performed_on duration_minutes failures"),
    )
    cc.add_leaf(
        group, "drills", "list restore drills", listing, status=True, paged=True, ids=("--batch",)
    )
    overdue = cc.table_handler(
        lambda store, args: drills.overdue_drills(store, as_of=cc.as_of_text(args)),
        cc.cols("code batch_code record_type scope due_on days_overdue"),
    )
    cc.add_leaf(group, "drills-overdue", "restore drills past due", overdue, as_of=True)
    drill_totals = cc.fields_handler(lambda store, args: drills.drill_summary(store))
    cc.add_leaf(group, "drill-summary", "restore drill totals", drill_totals)
