"""Record retention, legal hold and archive batch CLI commands.

Retention policies set how long each record type is kept; legal
holds block archiving for named records, and archive batches are
assessed, approved and completed as separate steps.
"""

import argparse

from truemark import archive_approval as approval
from truemark import archive_drills as drills
from truemark import cli_common as cc
from truemark import legal_holds, retention, retention_disposition, retention_policy
from truemark.archive_batches import assess_archive


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "retention", "record retention and legal holds")
    tables = cc.tables(
        group,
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
    )
    tables["report"].add_argument("--years", type=int, help="retention years, default 7")
    leaves = cc.leaves(
        group,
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
                "actor code record_type reason placed_on:on record_id:record customer_id:customer",
            ),
            actor=True,
            on=True,
            flags=("--code", "--record-type", "--reason"),
            ids=("--record", "--customer"),
        ),
    )
    leaves["policy"].add_argument("--years", type=int, required=True)
    _register_disposition(group)
    _register_archive(group)


def _register_disposition(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Due queue and guarded execution leaves as spec rows."""
    tables = cc.tables(
        group,
        cc.table(
            "disposition-queue",
            "records due for disposition, held flagged",
            lambda store, args: retention_disposition.disposition_queue(
                store,
                as_of=cc.as_of_text(args),
                record_type=args.record_type,
                limit=args.limit,
            ),
            "record_type record_id record_date cutoff_on days_overdue held",
            as_of=True,
            optional_flags=("--record-type",),
        ),
        cc.table(
            "disposition-summary",
            "due, held and executable by record type",
            lambda store, args: retention_disposition.queue_summary(
                store, as_of=cc.as_of_text(args)
            ),
            "record_type due held executable oldest_on",
            as_of=True,
        ),
        cc.table(
            "disposition-executions",
            "list disposition executions",
            lambda store, args: retention_disposition.list_executions(
                store, record_type=args.record_type, **cc.page_kwargs(args)
            ),
            "id code record_type method as_of executed_count held_skipped executed_on",
            paged=True,
            optional_flags=("--record-type",),
        ),
        cc.table(
            "disposition-lines",
            "records dispositioned by one execution",
            lambda store, args: retention_disposition.execution_lines(store, args.id),
            "id record_type record_id record_date",
            id_scoped=True,
        ),
        cc.table(
            "disposition-history",
            "disposition totals by record type and method",
            lambda store, args: retention_disposition.execution_summary(store),
            "record_type method executions records_dispositioned held_skipped last_executed_on",
        ),
    )
    tables["disposition-queue"].add_argument("--limit", type=int, default=100)
    leaves = cc.leaves(
        group,
        cc.leaf(
            "disposition-execute",
            "execute disposition for one record type",
            lambda store, args: retention_disposition.execute_disposition(
                store,
                actor=args.actor,
                code=args.code,
                record_type=args.record_type,
                method=args.method,
                as_of=cc.as_of_text(args),
                executed_on=args.on,
                limit=args.limit,
                note=args.note or "",
            ),
            actor=True,
            on=True,
            as_of=True,
            note=True,
            flags=("--code", "--record-type", "--method"),
        ),
    )
    leaves["disposition-execute"].add_argument("--limit", type=int, default=100)


def _register_archive(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Legal-hold release and archive batch leaves as spec rows."""
    cc.tables(
        group,
        cc.table(
            "archive-batches",
            "list archive batches",
            lambda store, args: approval.list_batches(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            "id code record_type as_of retention_years eligible held archived status",
            status=True,
            paged=True,
        ),
        cc.table(
            "archive-search",
            "search archive batches by text, status or record type",
            lambda store, args: drills.search_archive(
                store,
                query=args.query,
                status=args.status,
                record_type=args.record_type,
                **cc.page_kwargs(args),
            ),
            "id code record_type as_of eligible held archived status note",
            status=True,
            paged=True,
            optional_flags=("--query", "--record-type"),
        ),
    )
    leaves = cc.leaves(
        group,
        cc.leaf(
            "release-hold",
            "release a legal hold",
            cc.producer(legal_holds.release_hold, "actor hold_id:id released_on:on reason"),
            actor=True,
            on=True,
            id_scoped=True,
            flags=("--reason",),
        ),
        cc.leaf(
            "archive-assess",
            "assess an archive batch",
            lambda store, args: assess_archive(
                store,
                actor=args.actor,
                code=args.code,
                record_type=args.record_type,
                as_of=cc.as_of_text(args),
                retention_years=args.years,
                note=args.note,
            ),
            actor=True,
            as_of=True,
            flags=("--code", "--record-type"),
            optional_flags=("--note",),
        ),
        cc.leaf(
            "archive-approve",
            "approve an archive batch",
            cc.producer(approval.approve_batch, "actor batch_id:id"),
            actor=True,
            id_scoped=True,
        ),
        cc.leaf(
            "archive-reject",
            "reject an archive batch",
            cc.producer(approval.reject_batch, "actor batch_id:id"),
            actor=True,
            id_scoped=True,
        ),
        cc.leaf(
            "archive-complete",
            "complete an archive batch",
            cc.producer(approval.complete_batch, "actor batch_id:id completed_on:on archived"),
            actor=True,
            on=True,
            id_scoped=True,
            required_ids=("--archived",),
        ),
        cc.leaf(
            "archive-summary",
            "archive batch and hold totals",
            cc.producer(approval.archive_summary, ""),
        ),
    )
    leaves["archive-assess"].add_argument("--years", type=int)
    _register_drills(group)


def _register_drills(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Restore-drill leaves as spec rows."""
    cc.tables(
        group,
        cc.table(
            "drills",
            "list restore drills",
            lambda store, args: drills.list_drills(
                store, batch_id=args.batch, status=args.status, **cc.page_kwargs(args)
            ),
            "id code batch_id scope status due_on performed_on duration_minutes failures",
            status=True,
            paged=True,
            ids=("--batch",),
        ),
        cc.table(
            "drills-overdue",
            "restore drills past due",
            lambda store, args: drills.overdue_drills(store, as_of=cc.as_of_text(args)),
            "code batch_code record_type scope due_on days_overdue",
            as_of=True,
        ),
    )
    leaves = cc.leaves(
        group,
        cc.leaf(
            "drill-schedule",
            "schedule a restore drill for a completed batch",
            cc.producer(
                drills.schedule_drill,
                "actor code batch_id:batch scope scheduled_on:on due_on note?",
            ),
            actor=True,
            on=True,
            note=True,
            flags=("--code", "--scope", "--due-on"),
            required_ids=("--batch",),
        ),
        cc.leaf(
            "drill-complete",
            "record a performed restore drill",
            cc.producer(
                drills.complete_drill,
                "actor drill_id:id performed_on:on duration_minutes"
                " records_checked checksum_verified failures failure_detail?",
            ),
            actor=True,
            on=True,
            id_scoped=True,
            optional_flags=("--failure-detail",),
            required_ids=("--duration-minutes", "--records-checked"),
        ),
        cc.leaf(
            "drill-cancel",
            "cancel a scheduled drill",
            cc.producer(drills.cancel_drill, "actor drill_id:id"),
            actor=True,
            id_scoped=True,
        ),
        cc.leaf(
            "drill-summary",
            "restore drill totals",
            cc.producer(drills.drill_summary, ""),
        ),
    )
    leaves["drill-complete"].add_argument("--checksum-verified", action="store_true")
    leaves["drill-complete"].add_argument("--failures", type=int, default=0)
