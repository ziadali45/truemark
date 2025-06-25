"""Customer portal pack CLI command."""

import argparse

from truemark import cli_common as cc
from truemark import portal
from truemark.store import Store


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
