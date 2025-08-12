"""Out-of-tolerance impact case CLI commands."""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark import oot_actions, oot_closure, oot_impact, oot_report, oot_workflow
from truemark.oot_cases import failed_points, get_case, list_cases, open_case
from truemark.store import Store

Args = argparse.Namespace


def _open(store: Store, args: Args) -> Any:
    return open_case(
        store,
        actor=args.actor,
        code=args.code,
        job_id=args.job,
        opened_on=args.opened_on,
        lookback_days=args.lookback_days,
    )


def _list(store: Store, args: Args) -> Any:
    return list_cases(
        store, status=args.status, severity=args.severity, job_id=args.job, **cc.page_kwargs(args)
    )


def _points(store: Store, args: Args) -> Any:
    return failed_points(store, get_case(store, args.id).job_id)


def _assess(store: Store, args: Args) -> Any:
    return oot_impact.assess_case(
        store, actor=args.actor, case_id=args.id, assessed_on=args.on, note=args.note
    )


def _decide(store: Store, args: Args) -> Any:
    return oot_workflow.decide_case(
        store,
        actor=args.actor,
        case_id=args.id,
        decision=args.decision,
        decided_on=args.decided_on,
        note=args.note,
    )


def _notify(store: Store, args: Args) -> Any:
    return oot_workflow.record_notification(
        store, actor=args.actor, case_id=args.id, channel=args.channel, notified_on=args.notified_on
    )


def _link_nc(store: Store, args: Args) -> Any:
    return oot_closure.link_nonconformance(
        store, actor=args.actor, case_id=args.id, nonconformance_id=args.nonconformance
    )


def _raise_nc(store: Store, args: Args) -> Any:
    return oot_closure.raise_nonconformance(
        store, actor=args.actor, case_id=args.id, code=args.code
    )


def _add_action(store: Store, args: Args) -> Any:
    return oot_actions.add_action(
        store,
        actor=args.actor,
        case_id=args.id,
        title=args.title,
        owner=args.owner,
        due_on=args.due_on,
        created_on=args.created_on,
    )


def _close(store: Store, args: Args) -> Any:
    return oot_closure.close_case(
        store, actor=args.actor, case_id=args.id, closed_on=args.closed_on, note=args.note
    )


def _finish(outcome: str) -> Any:
    def handler(store: Store, args: Args) -> Any:
        return oot_actions.finish_action(
            store, actor=args.actor, action_id=args.id, outcome=outcome, on=args.on, note=args.note
        )

    return handler


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "oot", "out-of-tolerance impact cases")
    opening = cc.add_leaf(
        group,
        "open",
        "open a case from failed as-found points",
        cc.fields_handler(_open),
        actor=True,
        required_ids=("--job",),
        flags=("--code", "--opened-on"),
    )
    opening.add_argument(
        "--lookback-days", type=int, help="impact window in days (default: previous calibration)"
    )
    cols = cc.cols("id code job_id status severity worst_ratio failed_points opened_on")
    cc.add_leaf(
        group,
        "list",
        "list OOT cases",
        cc.table_handler(_list, cols),
        paged=True,
        status=True,
        ids=("--job",),
        optional_flags=("--severity",),
    )
    cc.add_show_leaf(group, "show one OOT case", get_case)
    cc.add_id_table_leaf(
        group,
        "points",
        "failed as-found points, worst first",
        _points,
        cc.cols("label nominal as_found deviation tolerance ratio excess unit"),
    )
    cc.add_id_leaf(
        group,
        "impact",
        "certificates and jobs in the window",
        cc.fields_handler(lambda store, args: oot_impact.impact(store, args.id)),
    )
    cc.add_transition_leaf(group, "assess", "snapshot the impact counts", _assess, note=True)
    cc.add_id_table_leaf(
        group,
        "assessments",
        "assessment snapshots for a case",
        lambda store, args: oot_impact.list_assessments(store, args.id),
        cc.cols(
            "id assessed_by assessed_on certificates_affected jobs_affected customers_affected note"
        ),
    )
    cc.add_id_leaf(
        group,
        "decide",
        "record the risk decision",
        cc.fields_handler(_decide),
        actor=True,
        flags=("--decision", "--decided-on", "--note"),
    )
    cc.add_id_leaf(
        group,
        "notify",
        "record customer notification",
        cc.fields_handler(_notify),
        actor=True,
        flags=("--channel", "--notified-on"),
    )
    link = cc.add_id_leaf(
        group, "link-nc", "link an existing nonconformance", cc.fields_handler(_link_nc), actor=True
    )
    link.add_argument("--nonconformance", type=int, required=True)
    cc.add_id_leaf(
        group,
        "raise-nc",
        "raise and link a nonconformance",
        cc.fields_handler(_raise_nc),
        actor=True,
        flags=("--code",),
    )
    cc.add_id_leaf(
        group,
        "add-action",
        "add a follow-up action",
        cc.fields_handler(_add_action),
        actor=True,
        flags=("--title", "--owner", "--due-on", "--created-on"),
    )
    actions = cc.add_id_table_leaf(
        group,
        "actions",
        "follow-up actions for a case",
        lambda store, args: oot_actions.list_actions(store, args.id, status=args.status),
        cc.cols("id title owner due_on status completed_on"),
    )
    actions.add_argument("--status", help="only actions in this status")
    for verb, outcome in (("complete-action", "done"), ("cancel-action", "cancelled")):
        cc.add_transition_leaf(
            group,
            verb,
            f"mark an action {outcome}",
            _finish(outcome),
            note=True,
        )
    cc.add_id_leaf(
        group,
        "close",
        "close a decided, notified, finished case",
        cc.fields_handler(_close),
        actor=True,
        flags=("--closed-on", "--note"),
    )
    cc.add_table_leaf(
        group,
        "overdue",
        "open actions past their due date",
        lambda store, args: oot_actions.overdue_actions(store, as_of=cc.as_of_text(args)),
        cc.cols("id case_code title owner due_on days_overdue"),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "summary",
        "cases by severity, decision and ageing",
        lambda store, args: oot_report.case_summary(store, as_of=cc.as_of_text(args)),
        cc.cols("dimension bucket cases"),
        as_of=True,
    )
