"""Skill-gap training-plan CLI commands.

Start from `training-plan gaps`: it reads procedure demand
against assessed levels, so the plan you open answers a
staffing question rather than a diary entry. Open with a
named mentor, work items in order with evidence, and finish
only after reassessment reaches the target — the finish
command refuses earlier, however complete the paperwork.
The overdue table names the mentor on every row, so the
weekly chase goes to the diary that slipped, and the
summary keeps gaps without a plan in front of reviewers.
"""

import argparse

from truemark import cli_common as cc
from truemark import training_plans, training_plans_report

_OPEN_SPEC = "actor technician_id:technician code instrument_type target_level# mentor"
_OPEN_SPEC += " opened_on:on due_on note?"
_ITEM_SPEC = "actor plan_id:id item_key done_on:on evidence"
_WAIVE_SPEC = "actor plan_id:id item_key reason done_on:on"
_FINISH_SPEC = "actor plan_id:id finished_on:on note"
_CANCEL_SPEC = "actor plan_id:id cancelled_on:on note"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "training-plan", "skill-gap training plans")
    cc.leaves(
        group,
        cc.leaf(
            "open",
            "open a plan against a measured skill gap",
            cc.producer(training_plans.open_plan, _OPEN_SPEC),
            actor=True,
            on=True,
            required_ids=("--technician",),
            flags=("--code", "--instrument-type", "--target-level", "--mentor", "--due-on"),
            optional_flags=("--note",),
        ),
        cc.actor_leaf(
            "complete",
            "complete the next plan item with evidence",
            cc.producer(training_plans.complete_item, _ITEM_SPEC),
            on=True,
            flags=("--item-key", "--evidence"),
        ),
        cc.actor_leaf(
            "waive",
            "waive an optional item with a reason",
            cc.producer(training_plans.waive_item, _WAIVE_SPEC),
            on=True,
            flags=("--item-key", "--reason"),
        ),
        cc.transition(
            "finish",
            "finish when reassessment reaches the target",
            cc.producer(training_plans.finish_plan, _FINISH_SPEC),
            flags=("--note",),
        ),
        cc.transition(
            "cancel",
            "cancel an open plan, keeping item evidence",
            cc.producer(training_plans.cancel_plan, _CANCEL_SPEC),
            flags=("--note",),
        ),
        cc.show_leaf(
            "show",
            "show one training plan",
            cc.producer(training_plans.get_plan, "plan_id:id"),
        ),
    )
    report = training_plans_report
    summary = cc.leaf(
        "summary",
        "plan totals beside the gap register",
        lambda store, ns: report.training_summary(store, as_of=cc.as_of_text(ns)),
        as_of=True,
    )
    cc.leaves(group, summary)
    cc.tables(
        group,
        cc.table(
            "gaps",
            "technicians below procedure demand",
            lambda store, ns: report.skill_gaps(store, as_of=cc.as_of_text(ns)),
            "technician_code instrument_type demand_level current_level gap has_open_plan",
            as_of=True,
        ),
        cc.table(
            "items",
            "plan items in position order",
            lambda store, ns: training_plans.plan_items(store, ns.id),
            "position item_key title kind required status evidence done_by done_on",
            id_scoped=True,
        ),
        cc.table(
            "list",
            "list training plans by due date",
            lambda store, ns: report.list_plans(store, status=ns.status, **cc.page_kwargs(ns)),
            "id code technician_id instrument_type target_level status mentor due_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "overdue",
            "open plans past their due date",
            lambda store, ns: report.overdue_plans(store, as_of=cc.as_of_text(ns)),
            "plan_id code technician_id instrument_type mentor due_on days_overdue next_item",
            as_of=True,
        ),
    )
    progress = cc.leaf(
        "progress",
        "required-item progress of one plan",
        lambda store, ns: report.plan_progress(store, ns.id, as_of=cc.as_of_text(ns)),
        id_scoped=True,
        as_of=True,
    )
    cc.leaves(group, progress)
