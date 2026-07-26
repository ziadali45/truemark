"""Customer onboarding CLI commands.

Start onboarding when the customer is won, not when their
first instrument arrives at the bench: `onboarding progress`
names the next step, and steps complete only in order, so
credit and contract cannot be skipped by enthusiasm. Waive
optional steps with the reason, finish only when required
steps are done, and work `onboarding overdue` before the
customer starts chasing their target date.

The history leaf matters when a customer returns after an
abandoned attempt: read the earlier track's notes before
starting a new one, especially a failed credit check. The
summary leaf is the Monday sales-review number — how many
tracks are live, how many are overdue, and how many are
ready to finish today with nothing but the finishing call
left. A ready-to-finish track sitting in the summary for a
second week is an owner problem, not a customer problem.
"""

import argparse

from truemark import cli_common as cc
from truemark import onboarding, onboarding_analytics, onboarding_outlook, onboarding_recovery

_START_SPEC = "actor customer_id:customer code owner started_on target_on note?"
_COMPLETE_SPEC = "actor onboarding_id:id step_key done_on:on note"
_WAIVE_SPEC = "actor onboarding_id:id step_key reason done_on:on"
_FINISH_SPEC = "actor onboarding_id:id finished_on:on note"
_ID_SPEC = "onboarding_id:id"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "onboarding", "customer onboarding workflow")
    cc.leaves(
        group,
        cc.leaf(
            "start",
            "start onboarding one customer",
            cc.producer(onboarding.start_onboarding, _START_SPEC),
            actor=True,
            required_ids=("--customer",),
            flags=("--code", "--owner", "--started-on", "--target-on"),
            optional_flags=("--note",),
        ),
        cc.actor_leaf(
            "complete",
            "complete the next onboarding step",
            cc.producer(onboarding.complete_step, _COMPLETE_SPEC),
            on=True,
            flags=("--step-key", "--note"),
        ),
        cc.actor_leaf(
            "waive",
            "waive an optional onboarding step",
            cc.producer(onboarding.waive_step, _WAIVE_SPEC),
            on=True,
            flags=("--step-key", "--reason"),
        ),
        cc.transition(
            "finish",
            "finish onboarding as active",
            cc.producer(onboarding.finish_onboarding, _FINISH_SPEC),
            flags=("--note",),
        ),
        cc.transition(
            "abandon",
            "abandon an onboarding track with a reason",
            cc.producer(onboarding.abandon_onboarding, _FINISH_SPEC),
            flags=("--note",),
        ),
        cc.show_leaf(
            "show",
            "show one onboarding track",
            cc.producer(onboarding.get_onboarding, _ID_SPEC),
        ),
        cc.show_leaf(
            "progress",
            "required-step progress and next step",
            cc.producer(onboarding.onboarding_progress, _ID_SPEC),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "steps",
            "onboarding steps in workflow order",
            cc.producer(onboarding.list_steps, "onboarding_id:id"),
            "position step_key title required status note done_by done_on",
            id_scoped=True,
        ),
        cc.table(
            "list",
            "list onboarding tracks by target date",
            cc.producer(onboarding.list_onboardings, "status limit offset"),
            "id code customer_id owner status started_on target_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "overdue",
            "in-progress tracks past their target date",
            cc.producer(onboarding.overdue_onboardings, "as_of@"),
            "onboarding_id code customer_id owner target_on days_overdue next_step",
            as_of=True,
        ),
        cc.table(
            "history",
            "every onboarding track for one customer",
            cc.producer(onboarding.customer_history, "customer_id:customer"),
            "id code owner status started_on target_on finished_on",
            required_ids=("--customer",),
        ),
    )
    cc.leaves(
        group,
        cc.leaf(
            "summary",
            "onboarding totals across the register",
            cc.producer(onboarding.onboarding_summary, "as_of@"),
            as_of=True,
        ),
    )
    _register_analytics(group)


def _register_analytics(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    cc.tables(
        group,
        cc.table(
            "funnel",
            "per-step reach and completion",
            cc.producer(onboarding_analytics.step_funnel, ""),
            "position step_key required reached done waived pending completion_pct",
        ),
        cc.table(
            "owners",
            "live load and track record per owner",
            cc.producer(onboarding_analytics.owner_load, "as_of@"),
            "owner in_progress overdue ready_to_finish active abandoned",
            as_of=True,
        ),
        cc.table(
            "cohorts",
            "tracks grouped by starting month",
            cc.producer(onboarding_analytics.monthly_cohorts, ""),
            "cohort started active abandoned in_progress activation_pct",
        ),
        cc.table(
            "step-durations",
            "days each step takes once it is next",
            cc.producer(onboarding_analytics.step_durations, ""),
            "position step_key settled median_days slowest_days",
        ),
    )
    stalled = cc.add_table_leaf(
        group,
        "stalled",
        "in-progress tracks gone quiet",
        cc.producer(onboarding_analytics.stall_report, "as_of@ quiet_days"),
        cc.cols("code owner next_step days_quiet days_overdue bucket"),
        as_of=True,
    )
    stalled.add_argument("--quiet-days", type=int, default=14, help="quiet threshold")
    cc.add_leaf(
        group,
        "cycle-times",
        "activation time and target honesty",
        cc.fields_handler(cc.producer(onboarding_analytics.cycle_times, "")),
    )
    cc.add_leaf(
        group,
        "bottleneck",
        "step where tracks wait longest or stop",
        cc.fields_handler(cc.producer(onboarding_analytics.bottleneck_step, "")),
    )
    cc.add_leaf(
        group,
        "forecast",
        "expected activations from live tracks",
        cc.fields_handler(cc.producer(onboarding_analytics.activation_forecast, "as_of@")),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "owner-forecast",
        "expected activations per owner, risk named",
        cc.producer(onboarding_outlook.owner_forecast, "as_of@"),
        cc.cols("owner live_tracks expected_activations_30d overdue_targets risk"),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "cohort-quality",
        "monthly cohorts on pace and waiver load",
        cc.producer(onboarding_outlook.cohort_quality, "limit#~12"),
        cc.cols("cohort started active abandoned waived_steps verdict"),
        optional_flags=("--limit",),
    )
    cc.add_table_leaf(
        group,
        "waivers",
        "which steps get waived, and how often",
        cc.producer(onboarding_outlook.waiver_analysis, ""),
        cc.cols("step_key required settled waived waived_pct verdict"),
    )
    cc.add_table_leaf(
        group,
        "owner-honesty",
        "finished tracks against promised targets",
        cc.producer(onboarding_outlook.owner_target_honesty, ""),
        cc.cols("owner finished on_target on_target_pct median_slip_days verdict"),
    )
    cc.add_table_leaf(
        group,
        "recovery-queue",
        "live tracks in recovery-call order",
        cc.producer(onboarding_recovery.recovery_queue, "as_of@ limit#~20"),
        cc.cols("code owner next_step days_overdue days_quiet urgency action"),
        as_of=True,
        optional_flags=("--limit",),
    )
    cc.add_table_leaf(
        group,
        "abandonment",
        "where abandoned tracks stopped",
        cc.producer(onboarding_recovery.abandonment_profile, ""),
        cc.cols("step_key abandoned_here share_pct median_days_before_leaving verdict"),
    )
    cc.add_table_leaf(
        group,
        "target-calibration",
        "promised target lengths against actuals",
        cc.producer(onboarding_analytics.target_calibration, ""),
        cc.cols("promised_days finished median_actual_days on_target_pct verdict"),
    )
    cc.add_table_leaf(
        group,
        "waiting-age",
        "how long live tracks wait at each step",
        cc.producer(onboarding_analytics.waiting_age, "as_of@"),
        cc.cols("step_key waiting median_wait_days oldest_wait_days verdict"),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "target-slack",
        "finished tracks against their promised date",
        cc.producer(onboarding_analytics.target_slack_profile, ""),
        cc.cols("bucket finished share_pct median_slack_days verdict"),
    )
