"""Validity export CLI leaves, on the certificate group.

These leaves are the bulk companion to ``public-lookup``: the
same public-safe fields for the whole register, for partners
who mirror validity rather than asking one number at a time.
Every leaf takes ``--as-of`` so a mirror pull can be replayed
for the date it claims to describe, and the export leaves
accept ``--verdict`` to pull one slice — past-due rows for a
recall mailing, superseded rows for a circulation check —
without exposing any non-public filter.

Read ``validity-summary`` before the export when the pull is
for a review: it carries the verdict totals and the 30/90-day
expiry horizons in one answer. Read ``validity-buckets`` when
the question is workload rather than compliance, and
``validity-expiring`` when the question is who to remind this
month. ``validity-csv`` returns the same rows as ingestible
CSV text with its row count, so a receiving system can check
it loaded every row the export claimed to send.
"""

import argparse

from truemark import cli_common as cc
from truemark import validity_export as export

_rows = cc.producer(export.export_rows, "as_of@ verdict limit offset")
_expiring = cc.producer(export.expiring_soon, "as_of@ within_days")


def register_validity(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Bulk validity leaves: export, expiring, summary, buckets, CSV."""
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "validity-export",
                "public-safe validity rows for the whole register",
                _rows,
                "number verdict days_to_due result issued_on next_due_on status current_number",
                as_of=True,
                paged=True,
                optional_flags=("--verdict",),
            ),
            cc.table(
                "validity-expiring",
                "current certificates due inside the reminder window",
                _expiring,
                "number verdict days_to_due next_due_on current_number",
                as_of=True,
            ),
            cc.table(
                "validity-buckets",
                "current certificates by days-to-due band",
                cc.producer(export.due_buckets, "as_of@"),
                "bucket certificates earliest_due_on",
                as_of=True,
            ),
        ],
    )
    tables["validity-expiring"].add_argument(
        "--within-days", type=int, default=90, help="reminder window in days"
    )
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "validity-summary",
                "validity verdict totals and expiry horizons",
                cc.producer(export.validity_summary, "as_of@"),
                as_of=True,
            ),
            cc.leaf(
                "validity-csv",
                "validity export as CSV text with its row count",
                cc.producer(export.export_csv, "as_of@ verdict"),
                as_of=True,
                optional_flags=("--verdict",),
            ),
        ],
    )
