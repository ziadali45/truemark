"""Customer notification CLI commands."""

import argparse
from collections.abc import Callable
from typing import Any

from truemark import cli_common as cc
from truemark import notifications, notifications_admin, notifications_export
from truemark import notifications_generate as generate
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "notification", "customer notifications")
    generators = (
        (
            "generate-due",
            "queue due-date reminders",
            generate.generate_due_reminders,
            "within_days",
        ),
        (
            "generate-certificates",
            "queue certificate-ready notices",
            generate.generate_certificate_ready,
            "since_days",
        ),
        (
            "generate-overdue",
            "queue overdue escalation digests",
            generate.generate_overdue_digest,
            "",
        ),
    )
    for verb, help_text, func, extra in generators:

        def produce(
            store: Store,
            args: argparse.Namespace,
            _func: Callable[..., Any] = func,
            _extra: str = extra,
        ) -> object:
            kwargs = {_extra: getattr(args, _extra)} if _extra else {}
            return _func(
                store,
                actor=args.actor,
                code=args.code,
                as_of=cc.as_of_text(args),
                **kwargs,
            )

        parser = cc.add_leaf(
            group,
            verb,
            help_text,
            cc.fields_handler(produce),
            actor=True,
            as_of=True,
            flags=("--code",),
        )
        if extra == "within_days":
            parser.add_argument("--within-days", type=int, default=30)
        elif extra == "since_days":
            parser.add_argument("--since-days", type=int, default=7)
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
    cc.add_id_leaf(group, "notices", "list notices in a batch", notices, status=True)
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
    ack_spec = "actor notice_id:id acknowledged_on:on"
    ack = cc.fields_handler(cc.producer(notifications_admin.acknowledge_notice, ack_spec))
    cc.add_id_leaf(group, "acknowledge", "acknowledge one notice", ack, actor=True, on=True)
