"""Customer portal pack CLI commands (v1 summary and v2 packs)."""

import argparse
import json
from pathlib import Path
from typing import Any

from truemark import cli_common as cc
from truemark import portal, portal_pack
from truemark.errors import ValidationError
from truemark.store import Store


def _export(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    pack = portal_pack.export_pack(
        store,
        actor=args.actor,
        customer_id=args.customer,
        as_of=cc.as_of_text(args),
        scope=args.scope or "full",
    )
    manifest = pack["manifest"]
    text = (
        f"portal pack v{manifest['format_version']} for {manifest['customer_code']}"
        f" ({manifest['scope']}, export {pack['export_id']},"
        f" checksum {manifest['pack_checksum'][:12]})"
    )
    return pack, text


def _verify_pack_file(store: Store, args: argparse.Namespace) -> object:
    try:
        pack = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValidationError(f"cannot read pack file {args.file}: {error}") from error
    if not isinstance(pack, dict):
        raise ValidationError("pack file must contain a JSON object")
    return portal_pack.verify_pack(pack)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "portal", "customer portal exports")

    def pack(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        data = portal.build_customer_pack(
            store, customer_id=args.customer, as_of=cc.as_of_text(args)
        )
        return data, portal.render_pack_markdown(data)

    cc.add_leaf(
        group,
        "pack",
        "export one customer's summary pack",
        pack,
        as_of=True,
        required_ids=("--customer",),
    )
    cc.add_leaf(
        group,
        "export",
        "export a versioned v2 pack and record it",
        _export,
        actor=True,
        as_of=True,
        required_ids=("--customer",),
        optional_flags=("--scope",),
    )
    exports = cc.table_handler(
        lambda store, args: portal_pack.list_exports(
            store, customer_id=args.customer, scope=args.scope, **cc.page_kwargs(args)
        ),
        cc.cols("id customer_id scope generated_on since_on item_count pack_checksum"),
    )
    cc.add_leaf(
        group,
        "exports",
        "list recorded portal exports",
        exports,
        paged=True,
        ids=("--customer",),
        optional_flags=("--scope",),
    )
    cc.add_leaf(
        group,
        "verify-pack",
        "verify a v2 pack JSON file against its manifest",
        cc.fields_handler(_verify_pack_file),
        flags=("--file",),
    )
    verify_export = cc.fields_handler(lambda store, args: portal_pack.verify_export(store, args.id))
    cc.add_id_leaf(group, "verify-export", "verify a recorded export", verify_export)
