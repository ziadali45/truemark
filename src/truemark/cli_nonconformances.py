"""Nonconformance CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark.nonconformances import (
    close_nonconformance,
    list_nonconformances,
    open_nonconformance_by_severity,
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "nonconformance", "nonconformances")
    cc.add_leaf(
        group,
        "open",
        "open a nonconformance",
        cc.fields_handler(
            cc.producer(
                open_nonconformance_by_severity,
                "actor job_id:job code severity description opened_on",
            )
        ),
        actor=True,
        required_ids=("--job",),
        flags=("--code", "--severity", "--description", "--opened-on"),
    )
    listing = cc.add_leaf(
        group,
        "list",
        "list nonconformances",
        cc.table_handler(
            cc.producer(list_nonconformances, "job_id:job open_only limit offset"),
            cc.cols("id job_id code severity status opened_on"),
        ),
        paged=True,
        ids=("--job",),
    )
    listing.add_argument("--open-only", action="store_true")
    cc.add_id_leaf(
        group,
        "close",
        "close a nonconformance",
        cc.fields_handler(cc.producer(close_nonconformance, "actor nc_id:id resolution closed_on")),
        actor=True,
        flags=("--resolution", "--closed-on"),
    )
