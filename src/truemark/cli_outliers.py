"""Replicate and outlier-review CLI leaves (under ``measurement``).

The statistical review lives with the measurement points it
judges: record replicates, run Grubbs/Dixon over a point or a
whole job, then hold, release or confirm whatever was flagged.
Leaves are declared as data rows — verb, help, producer spec and
options — because every leaf here is the same shape: an id, an
actor where it mutates, and a phase or a decision note.
"""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark import outlier_review, outlier_workflow, replicates
from truemark.store import Store

_REVIEW_COLUMNS = (
    "id job_id point_id phase method sample_size suspect_value"
    " statistic critical_value status reviewed_by reviewed_on"
)

# (verb, help, domain function, producer spec, leaf options)
_ID_LEAVES: list[tuple[str, str, Any, str, dict[str, Any]]] = [
    (
        "replicate-add",
        "record a replicate reading for a point",
        replicates.add_replicate,
        "actor point_id:id phase value recorded_on:on note?",
        {"actor": True, "on": True, "note": True, "flags": ("--phase", "--value")},
    ),
    (
        "replicate-summary",
        "replicate count, mean, sd and range for a point phase",
        replicates.replicate_summary,
        "point_id:id phase",
        {"flags": ("--phase",)},
    ),
    (
        "outlier-hold",
        "hold a flagged outlier review for investigation",
        outlier_workflow.hold_review,
        "actor review_id:id decided_on:on note?",
        {"actor": True, "on": True, "note": True},
    ),
    (
        "outlier-release",
        "release a flagged review as honest scatter (second person)",
        outlier_workflow.release_review,
        "actor review_id:id decided_on:on note",
        {"actor": True, "on": True, "note": True},
    ),
    (
        "outlier-confirm",
        "confirm a flagged review as an outlier to exclude",
        outlier_workflow.confirm_review,
        "actor review_id:id decided_on:on note",
        {"actor": True, "on": True, "note": True},
    ),
]


def _review_point(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    rows = outlier_review.review_point(
        store, actor=args.actor, point_id=args.id, phase=args.phase, reviewed_on=args.on
    )
    return cc.table_outcome(rows, cc.cols(_REVIEW_COLUMNS))


def register(measurements: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    cc.register_leaves(
        measurements,
        [
            cc.leaf(verb, help_text, cc.producer(fn, spec), **opts)
            for verb, help_text, fn, spec, opts in _ID_LEAVES
        ],
        id_scoped=True,
    )
    # The job-wide review is scoped by --job, not by a positional id.
    cc.register_leaves(
        measurements,
        [
            cc.leaf(
                "outlier-review-job",
                "run outlier review over every point of a job",
                cc.producer(outlier_review.review_job, "actor job_id:job phase reviewed_on:on"),
                actor=True,
                on=True,
                required_ids=("--job",),
                flags=("--phase",),
            )
        ],
    )
    cc.add_id_leaf(
        measurements,
        "outlier-review",
        "run Grubbs and Dixon over a point's replicates",
        _review_point,
        actor=True,
        on=True,
        flags=("--phase",),
    )
    cc.register_tables(
        measurements,
        [
            cc.table(
                "replicate-list",
                "list replicate readings for a point",
                lambda store, args: replicates.list_replicates(store, args.id, phase=args.phase),
                "id phase value recorded_by recorded_on note",
                optional_flags=("--phase",),
            )
        ],
        id_scoped=True,
    )
    cc.register_tables(
        measurements,
        [
            cc.table(
                "outlier-list",
                "list outlier reviews by job, point or status",
                lambda store, args: outlier_review.list_reviews(
                    store, job_id=args.job, point_id=args.point, status=args.status
                ),
                _REVIEW_COLUMNS,
                status=True,
                ids=("--job", "--point"),
            )
        ],
    )
