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
from truemark import onboarding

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
            lambda store, args: onboarding.list_steps(store, args.id),
            "position step_key title required status note done_by done_on",
            id_scoped=True,
        ),
        cc.table(
            "list",
            "list onboarding tracks by target date",
            lambda store, args: onboarding.list_onboardings(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            "id code customer_id owner status started_on target_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "overdue",
            "in-progress tracks past their target date",
            lambda store, args: onboarding.overdue_onboardings(store, as_of=cc.as_of_text(args)),
            "onboarding_id code customer_id owner target_on days_overdue next_step",
            as_of=True,
        ),
        cc.table(
            "history",
            "every onboarding track for one customer",
            lambda store, args: onboarding.customer_history(store, args.customer),
            "id code owner status started_on target_on finished_on",
            required_ids=("--customer",),
        ),
    )
    cc.leaves(
        group,
        cc.leaf(
            "summary",
            "onboarding totals across the register",
            lambda store, args: onboarding.onboarding_summary(store, as_of=cc.as_of_text(args)),
            as_of=True,
        ),
    )
