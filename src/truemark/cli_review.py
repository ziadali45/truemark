"""Management review CLI command."""

import argparse

from truemark import cli_common as cc
from truemark import review
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "review", "management review")

    def pack(store: Store, args: argparse.Namespace) -> tuple[object, str]:
        data = review.management_review(store, as_of=cc.as_of_text(args))
        return data, review.render_review_markdown(data)

    parser = cc.add_leaf(group, "pack", "management review pack", pack)
    cc.add_as_of(parser)
