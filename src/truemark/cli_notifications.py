"""Customer notification CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import notifications, notifications_admin, notifications_export
from truemark import notifications_generate as generate
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "notification", "customer notifications")

    def due(store: Store, args: argparse.Namespace) -> object:
        return generate.generate_due_reminders(
            store,
            actor=args.actor,
            code=args.code,
            as_of=cc.as_of_text(args),
            within_days=args.within_days,
        )

    parser = cc.add_leaf(
        group,
        "generate-due",
        "queue due-date reminders",
        cc.fields_handler(due),
        actor=True,
        as_of=True,
    )
    cc.add_flags(parser, ("--code",))
    cc.add_within_days(parser, default=30)

    def ready(store: Store, args: argparse.Namespace) -> object:
        return generate.generate_certificate_ready(
            store,
            actor=args.actor,
            code=args.code,
            as_of=cc.as_of_text(args),
            since_days=args.since_days,
        )

    parser = cc.add_leaf(
        group,
        "generate-certificates",
        "queue certificate-ready notices",
        cc.fields_handler(ready),
        actor=True,
        as_of=True,
    )
    cc.add_flags(parser, ("--code",))
    parser.add_argument("--since-days", type=int, default=7)

    def overdue(store: Store, args: argparse.Namespace) -> object:
        return generate.generate_overdue_digest(
            store, actor=args.actor, code=args.code, as_of=cc.as_of_text(args)
        )

    parser = cc.add_leaf(
        group,
        "generate-overdue",
        "queue overdue escalation digests",
        cc.fields_handler(overdue),
        actor=True,
        as_of=True,
    )
    cc.add_flags(parser, ("--code",))
    parser = cc.add_listing_leaf(
        group,
        "list notification batches",
        lambda store, args: notifications.list_batches(
            store, kind=args.kind, status=args.status, **cc.page_kwargs(args)
        ),
        ["id", "code", "kind", "created_on", "created_by", "status", "exported_on"],
        ("--kind", "--status"),
    )
    notices = cc.table_handler(
        lambda store, args: notifications.list_notices(store, args.id, status=args.status),
        ["id", "recipient", "subject", "entity_type", "entity_id", "status"],
    )
    parser = cc.add_id_leaf(group, "notices", "list notices in a batch", notices)
    cc.add_status_filter(parser)
    counts = cc.fields_handler(lambda store, args: notifications_admin.batch_counts(store, args.id))
    cc.add_id_leaf(group, "counts", "notice counts by status", counts)

    def export(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        rendered = notifications_export.export_batch(
            store,
            actor=args.actor,
            batch_id=args.id,
            format=args.format,
            exported_on=cc.as_of_text(args),
        )
        return {"batch_id": args.id, "format": args.format, "content": rendered}, rendered

    parser = cc.add_id_leaf(
        group, "export", "export a batch and mark it exported", export, actor=True, as_of=True
    )
    parser.add_argument("--format", default="text", help="csv, json or text")
    ack = cc.fields_handler(
        lambda store, args: notifications_admin.acknowledge_notice(
            store, actor=args.actor, notice_id=args.id, acknowledged_on=args.on
        )
    )
    parser = cc.add_id_leaf(group, "acknowledge", "acknowledge one notice", ack, actor=True)
    cc.add_on(parser)
