"""Record retention CLI command."""

import argparse

from truemark import cli_common as cc
from truemark import retention


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "retention", "record retention reporting")
    report = cc.table_handler(
        lambda store, args: retention.retention_report(
            store, as_of=cc.as_of_text(args), retention_years=args.years
        ),
        ["record_type", "total", "within_retention", "eligible_for_archive", "oldest_on"],
    )
    parser = cc.add_leaf(group, "report", "archival eligibility by record type", report)
    cc.add_as_of(parser)
    parser.add_argument("--years", type=int, default=7)
