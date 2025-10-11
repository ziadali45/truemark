"""Audit-trail activity and tamper-evident export CLI commands.

``activity verify`` exits 0 when the chain (and signature, when present
or required) checks out, 1 with the full problem list when a parseable
file fails verification, and 2 when the file cannot be read as an audit
export at all. Passing ``--actor`` also records the outcome on the
batch when this database knows it.
"""

import argparse
from pathlib import Path

from truemark import activity, audit_export, audit_verify
from truemark import cli_common as cc
from truemark.errors import PartialError
from truemark.render import render_fields
from truemark.store import Store


def _export(store: Store, args: argparse.Namespace) -> object:
    return audit_export.export_audit(
        store,
        actor=args.actor,
        code=args.code,
        output=Path(args.output),
        force=args.force,
        sign=args.sign,
        filter_actor=args.filter_actor,
        action=args.action,
        entity_type=args.entity_type,
        since=args.since,
        until=args.until,
        from_id=args.from_id,
        to_id=args.to_id,
    )


def _verify(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    if args.actor:
        result = audit_export.verify_and_record(
            store, actor=args.actor, path=Path(args.file), require_signature=args.require_signature
        )
    else:
        result = audit_verify.verify_audit_export(
            Path(args.file), require_signature=args.require_signature
        )
    text = render_fields(result)
    if not result.ok:
        raise PartialError(
            f"audit export {result.batch_code} failed verification: "
            f"{len(result.problems)} problem(s)",
            payload=result,
            text=text,
        )
    return result, text


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "activity", "audit-trail analytics")
    parsers = cc.register_tables(
        group,
        [
            cc.table(
                "actors",
                "activity per actor",
                lambda store, args: activity.actor_activity(store),
                "actor actions entity_types first_seen last_seen",
            ),
            cc.table(
                "actions",
                "counts per action",
                lambda store, args: activity.action_counts(store),
                "action total actors",
            ),
            cc.table(
                "days",
                "busiest audit days",
                lambda store, args: activity.busiest_days(store, limit=args.limit),
                "day actions actors",
            ),
            cc.table(
                "batches",
                "audit export batches",
                lambda store, args: audit_export.list_audit_batches(
                    store, status=args.status, **cc.page_kwargs(args)
                ),
                "code entry_count first_entry_id last_entry_id signed status created_by",
                status=True,
                paged=True,
            ),
        ],
    )
    timeline = cc.table_handler(
        lambda store, args: activity.entity_timeline(
            store, entity_type=args.entity_type, entity_id=args.id
        ),
        cc.cols("id actor action detail created_at"),
    )
    cc.add_id_leaf(group, "entity", "audit story of one entity", timeline, flags=("--entity-type",))
    parsers["days"].add_argument("--limit", type=int, default=10)
    parser = cc.add_leaf(
        group,
        "export",
        "export audit entries as a chained JSON file",
        cc.fields_handler(_export),
        actor=True,
    )
    cc.add_flags(parser, ("--code", "--output"))
    cc.add_flags(parser, (), ("--filter-actor", "--action", "--entity-type", "--since", "--until"))
    parser.add_argument("--from-id", type=int)
    parser.add_argument("--to-id", type=int)
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    parser.add_argument("--sign", action="store_true", help="require the signing key env var")
    parser = cc.add_leaf(group, "verify", "verify a chained audit export file", _verify)
    parser.add_argument("--file", required=True)
    parser.add_argument("--actor", help="record the outcome on the batch")
    parser.add_argument("--require-signature", action="store_true")
    batch = cc.fields_handler(lambda store, args: audit_export.get_audit_batch(store, args.code))
    parser = cc.add_leaf(group, "batch", "show one audit export batch", batch)
    parser.add_argument("--code", required=True)
