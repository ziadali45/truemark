"""Report snapshot CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import snapshots
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "snapshot", "scheduled report snapshots")

    def capture(store: Store, args: argparse.Namespace) -> object:
        snap = snapshots.capture_snapshot(
            store,
            actor=args.actor,
            code=args.code,
            kind=args.kind,
            as_of=cc.as_of_text(args),
        )
        return {**snap._asdict(), "payload": snapshots.snapshot_payload(snap)}

    parser = cc.add_leaf(
        group,
        "capture",
        "capture a report snapshot",
        cc.fields_handler(capture),
        actor=True,
        as_of=True,
    )
    cc.add_flags(parser, ("--code",))
    parser.add_argument("--kind", required=True, help="lab_summary, operations or quality")
    parser = cc.add_listing_leaf(
        group,
        "list report snapshots",
        lambda store, args: snapshots.list_snapshots(store, kind=args.kind, **cc.page_kwargs(args)),
        ["id", "code", "kind", "as_of", "created_by"],
        ("--kind",),
    )

    def show_payload(store: Store, snapshot_id: int) -> dict[str, object]:
        snap = snapshots.get_snapshot(store, snapshot_id)
        return {**snap._asdict(), "payload": snapshots.snapshot_payload(snap)}

    cc.add_show_leaf(group, "show one snapshot with payload", show_payload)
    compare = cc.table_handler(
        lambda store, args: snapshots.compare_snapshots(
            store, before_id=args.before, after_id=args.after
        ),
        ["key", "before", "after", "change"],
    )
    parser = cc.add_leaf(group, "compare", "compare two snapshots", compare)
    cc.add_id_arg(parser, "--before", required=True)
    cc.add_id_arg(parser, "--after", required=True)
