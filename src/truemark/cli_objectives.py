"""Quality objective and KPI CLI commands.

Manual objectives are recorded; computed ones (on-time, NC and
complaint counts) are derived from existing records. ``objective
breaches`` lists active objectives whose latest measurement is
warning, breach or missing entirely.
"""

import argparse

from truemark import cli_common as cc
from truemark import objectives, objectives_measure, objectives_report


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "objective", "quality objectives and KPIs")
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "create",
                "define a quality objective",
                cc.producer(
                    objectives.create_objective,
                    "actor code name metric_kind direction target_value threshold_value"
                    " period owner unit? note?",
                ),
                actor=True,
                flags=(
                    "--code",
                    "--name",
                    "--metric-kind",
                    "--direction",
                    "--target-value",
                    "--threshold-value",
                    "--period",
                    "--owner",
                ),
                optional_flags=("--unit", "--note"),
            ),
            cc.leaf(
                "record",
                "record a manual KPI measurement",
                cc.producer(
                    objectives_measure.record_measurement,
                    "actor objective_id:id period_start period_end value recorded_on:on note?",
                ),
                actor=True,
                on=True,
                note=True,
                flags=("--period-start", "--period-end", "--value"),
            ),
            cc.leaf(
                "compute",
                "compute a KPI measurement from records",
                cc.producer(
                    objectives_measure.compute_measurement,
                    "actor objective_id:id start_on:period_start end_on:period_end"
                    " recorded_on:on note?",
                ),
                actor=True,
                on=True,
                note=True,
                flags=("--period-start", "--period-end"),
            ),
            cc.leaf(
                "retire",
                "retire a quality objective",
                cc.producer(objectives_measure.retire_objective, "actor objective_id:id"),
                actor=True,
            ),
        ],
    )
    for verb in ("record", "compute", "retire"):
        parsers[verb].add_argument("id", type=int)
    cc.add_show_leaf(group, "show one objective", objectives.get_objective)
    cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list quality objectives",
                lambda store, args: objectives.list_objectives(
                    store, active_only=args.active_only, **cc.page_kwargs(args)
                ),
                "id code name metric_kind direction target_value threshold_value"
                " period owner active",
                paged=True,
                active_only=True,
            ),
            cc.table(
                "breaches",
                "objectives not meeting target",
                lambda store, args: objectives_report.objective_breaches(store),
                "code name owner metric_kind latest_period latest_value status periods_measured",
            ),
            cc.table(
                "summary",
                "KPI status counts per objective",
                lambda store, args: objectives_report.objective_summary(store),
                "code metric_kind owner periods_measured met warning breach latest_status",
            ),
        ],
    )
    cc.add_id_table_leaf(
        group,
        "measurements",
        "measurements of one objective",
        lambda store, args: objectives_measure.list_measurements(store, args.id),
        ["id", "period_start", "period_end", "value", "source", "recorded_by", "recorded_on"],
    )
    cc.add_id_table_leaf(
        group,
        "trend",
        "KPI trend for one objective",
        lambda store, args: objectives_report.objective_trend(store, args.id),
        [
            "code",
            "period_start",
            "period_end",
            "value",
            "target_value",
            "threshold_value",
            "status",
            "delta",
            "source",
        ],
    )
