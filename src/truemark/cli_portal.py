"""Customer portal pack CLI commands (v1 summary and v2 packs)."""

import argparse
import json
from pathlib import Path
from typing import Any

from truemark import cli_common as cc
from truemark import portal, portal_pack
from truemark.errors import ValidationError
from truemark.store import Store


def _pack(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    data = portal.build_customer_pack(store, customer_id=args.customer, as_of=cc.as_of_text(args))
    return data, portal.render_pack_markdown(data)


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
    tuple_leaves: list[tuple[str, str, cc.Handler, dict[str, Any]]] = [
        (
            "pack",
            "export one customer's summary pack",
            _pack,
            {"as_of": True, "required_ids": ("--customer",)},
        ),
        (
            "export",
            "export a versioned v2 pack and record it",
            _export,
            {
                "actor": True,
                "as_of": True,
                "required_ids": ("--customer",),
                "optional_flags": ("--scope",),
            },
        ),
    ]
    for verb, help_text, handler, opts in tuple_leaves:
        cc.add_leaf(group, verb, help_text, handler, **opts)
    tables = [
        cc.table(
            "exports",
            "list recorded portal exports",
            lambda s, a: portal_pack.list_exports(
                s, customer_id=a.customer, scope=a.scope, **cc.page_kwargs(a)
            ),
            "id customer_id scope generated_on since_on item_count pack_checksum",
            paged=True,
            ids=("--customer",),
            optional_flags=("--scope",),
        )
    ]
    cc.register_tables(group, tables)
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "verify-pack",
                "verify a v2 pack JSON file against its manifest",
                _verify_pack_file,
                flags=("--file",),
            )
        ],
    )
    verify = cc.producer(portal_pack.verify_export, "export_id:id")
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "verify-export",
                "verify a recorded export",
                verify,
            )
        ],
        id_scoped=True,
    )
