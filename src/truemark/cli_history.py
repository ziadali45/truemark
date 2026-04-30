"""Equipment history analytics CLI leaves, on the instrument group.

The timeline shows one instrument's story; these leaves show
what the fleet history means: `instrument history-stats` for
one instrument against its interval, `instrument history-fleet`
for overdue load and pass rate, `instrument history-risk` for
the reminder queue, `instrument history-gaps` for the longest
silences, `instrument history-results` for a period's outcome
mix, and `instrument history-types` for where policy should
change. Every leaf states its date or period so a review can
replay the position it discussed.
"""

import argparse

from truemark import cli_common as cc
from truemark import equipment_history as history
from truemark.store import Store


def _stats(store: Store, args: argparse.Namespace) -> history.InstrumentStats:
    return history.instrument_stats(store, args.id, as_of=cc.as_of_text(args))


def _results(store: Store, args: argparse.Namespace) -> history.ResultMix:
    start, end = cc.date_range(args)
    return history.result_mix(store, start=start.isoformat(), end=end.isoformat())


def register_history(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """History analytics leaves: stats, fleet, risk, gaps, results, types."""
    parsers = cc.leaves(
        group,
        cc.leaf(
            "history-stats",
            "calibration history position for one instrument",
            _stats,
            as_of=True,
            id_scoped=True,
        ),
        cc.leaf(
            "history-fleet",
            "fleet overdue load, horizons and pass rate",
            lambda store, args: history.fleet_summary(store, as_of=cc.as_of_text(args)),
            as_of=True,
        ),
        cc.leaf(
            "history-results",
            "certificate outcome mix for a period",
            _results,
        ),
    )
    tables = cc.tables(
        group,
        cc.table(
            "history-risk",
            "instruments overdue or due inside the window",
            lambda store, args: history.due_risk(
                store, as_of=cc.as_of_text(args), within_days=args.within_days
            ),
            "instrument_id code instrument_type next_due_on days_to_due interval_months",
            as_of=True,
        ),
        cc.table(
            "history-gaps",
            "longest gaps between calibrations",
            lambda store, args: history.gap_leaders(store, limit=args.limit),
            "instrument_id code instrument_type calibrations longest_gap_days"
            " mean_gap_days interval_months",
            paged=True,
        ),
        cc.table(
            "history-types",
            "overdue load and pass rate by instrument type",
            lambda store, args: history.type_summary(store, as_of=cc.as_of_text(args)),
            "instrument_type instruments overdue never_calibrated certificates pass_rate_pct",
            as_of=True,
        ),
    )
    tables["history-risk"].add_argument(
        "--within-days", type=int, default=90, help="reminder window in days"
    )
    cc.add_date_range(parsers["history-results"])
