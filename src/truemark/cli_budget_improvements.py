"""Budget improvement CLI leaves, registered on the procedure group.

Sensitivity ranking names the dominant component; these leaves
open tracked improvement work against it, record progress from
the live budget, and refuse completion until the estimate meets
its target. The overdue and dominant listings are the review
agenda: work past due, and open work ranked by variance share.
"""

import argparse

from truemark import budget_improvement_report as report
from truemark import budget_improvements as improvements
from truemark import cli_common as cc

_OPEN_SPEC = (
    "actor procedure_id:procedure code component_name:component owner"
    " target_estimate:target opened_on due_on"
)
_CLOSE_SPEC = "actor improvement_id:id closed_on:on note"
_COLUMNS = (
    "id code procedure_id component_name owner status baseline_estimate"
    " baseline_share_pct target_estimate due_on"
)


def register_improvements(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Improvement lifecycle and report leaves as spec rows."""
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "improvement-open",
                "open improvement work on a budget component",
                cc.producer(improvements.open_improvement, _OPEN_SPEC),
                actor=True,
                procedure=True,
                flags=(
                    "--code",
                    "--component",
                    "--owner",
                    "--target",
                    "--opened-on",
                    "--due-on",
                ),
            ),
            cc.actor_leaf(
                "improvement-progress",
                "record improvement progress from the live budget",
                cc.producer(
                    improvements.record_progress,
                    "actor improvement_id:id recorded_on:on note?",
                ),
                on=True,
                note=True,
            ),
            cc.transition(
                "improvement-complete",
                "complete an improvement whose estimate meets target",
                cc.producer(improvements.complete_improvement, _CLOSE_SPEC),
                flags=("--note",),
            ),
            cc.transition(
                "improvement-abandon",
                "abandon an improvement with a reason",
                cc.producer(improvements.abandon_improvement, _CLOSE_SPEC),
                flags=("--note",),
            ),
            cc.show_leaf(
                "improvement-show",
                "show one budget improvement",
                cc.producer(improvements.get_improvement, "improvement_id:id"),
            ),
            cc.show_leaf(
                "improvement-position",
                "latest position against baseline and target",
                cc.producer(report.improvement_progress, "improvement_id:id"),
            ),
            cc.leaf(
                "improvement-summary",
                "improvement status and overdue totals",
                lambda store, args: report.improvement_summary(store, as_of=cc.as_of_text(args)),
                as_of=True,
            ),
        ],
    )
    cc.tables(
        group,
        cc.table(
            "improvements",
            "list budget improvements",
            lambda store, args: improvements.list_improvements(
                store,
                procedure_id=args.procedure,
                status=args.status,
                owner=args.owner,
                **cc.page_kwargs(args),
            ),
            _COLUMNS,
            status=True,
            paged=True,
            ids=("--procedure",),
            optional_flags=("--owner",),
        ),
        cc.table(
            "improvement-updates",
            "list progress updates for an improvement",
            lambda store, args: improvements.list_updates(store, args.id),
            "id recorded_on recorded_by component_estimate share_pct expanded note",
            id_scoped=True,
        ),
        cc.table(
            "improvement-overdue",
            "open improvements past their due date",
            lambda store, args: report.overdue_improvements(store, as_of=cc.as_of_text(args)),
            "id code procedure_id component_name owner due_on days_overdue",
            as_of=True,
        ),
        cc.table(
            "improvement-dominant",
            "open improvements ranked by variance share",
            lambda store, args: report.dominant_open(store),
            _COLUMNS,
        ),
        cc.table(
            "improvement-owners",
            "open improvement work grouped by owner",
            lambda store, args: report.owner_workload(store, as_of=cc.as_of_text(args)),
            "owner open_count overdue_count completed_count largest_share_pct",
            as_of=True,
        ),
        cc.table(
            "improvement-stale",
            "open improvements with no recent progress update",
            lambda store, args: report.stale_improvements(store, as_of=cc.as_of_text(args)),
            "id code component_name owner opened_on last_update_on days_since_update",
            as_of=True,
        ),
    )
