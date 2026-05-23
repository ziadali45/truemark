"""Out-of-tolerance impact case CLI commands."""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark import oot_actions, oot_closure, oot_impact, oot_report, oot_workflow
from truemark.oot_cases import failed_points, get_case, list_cases, open_case
from truemark.store import Store

Args = argparse.Namespace


def _list(store: Store, args: Args) -> Any:
    return list_cases(
        store, status=args.status, severity=args.severity, job_id=args.job, **cc.page_kwargs(args)
    )


def _points(store: Store, args: Args) -> Any:
    return failed_points(store, get_case(store, args.id).job_id)


def _overdue(store: Store, args: Args) -> Any:
    return oot_actions.overdue_actions(store, as_of=cc.as_of_text(args))


def _summary(store: Store, args: Args) -> Any:
    return oot_report.case_summary(store, as_of=cc.as_of_text(args))


def _finish(outcome: str) -> Any:
    def handler(store: Store, args: Args) -> Any:
        return oot_actions.finish_action(
            store, actor=args.actor, action_id=args.id, outcome=outcome, on=args.on, note=args.note
        )

    return handler


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "oot", "out-of-tolerance impact cases")
    opening = cc.producer(open_case, "actor code job_id:job opened_on lookback_days")
    opts: dict[str, Any] = {"actor": True, "required_ids": ("--job",)}
    opts["flags"] = ("--code", "--opened-on")
    parsers = cc.leaves(group, cc.leaf("open", "open a case", opening, **opts))
    parsers["open"].add_argument("--lookback-days", type=int, help="impact window in days")
    cols = "id code job_id status severity worst_ratio failed_points opened_on"
    opts = {"paged": True, "status": True, "ids": ("--job",), "optional_flags": ("--severity",)}
    cc.tables(group, cc.table("list", "list OOT cases", _list, cols, **opts))
    cc.add_show_leaf(group, "show one OOT case", get_case)
    assessments = cc.producer(oot_impact.list_assessments, "case_id:id")
    actions = cc.producer(oot_actions.list_actions, "case_id:id status")
    parsers = cc.tables(
        group,
        cc.table(
            "points",
            "failed points, worst first",
            _points,
            "label nominal as_found deviation tolerance ratio excess unit",
        ),
        cc.table(
            "assessments",
            "assessment snapshots",
            assessments,
            "id assessed_by assessed_on certificates_affected jobs_affected"
            " customers_affected note",
        ),
        cc.table(
            "actions",
            "follow-up actions",
            actions,
            "id title owner due_on status completed_on",
        ),
        id_scoped=True,
    )
    parsers["actions"].add_argument("--status", help="only actions in this status")
    impact = cc.producer(oot_impact.impact, "case_id:id")
    transition: dict[str, Any] = {"actor": True, "on": True, "note": True}
    assess = cc.producer(oot_impact.assess_case, "actor case_id:id assessed_on:on note")
    decide = cc.producer(oot_workflow.decide_case, "actor case_id:id decision decided_on note")
    notify = cc.producer(oot_workflow.record_notification, "actor case_id:id channel notified_on")
    link = cc.producer(
        oot_closure.link_nonconformance, "actor case_id:id nonconformance_id:nonconformance"
    )
    raise_nc = cc.producer(oot_closure.raise_nonconformance, "actor case_id:id code")
    add = cc.producer(oot_actions.add_action, "actor case_id:id title owner due_on created_on")
    close = cc.producer(oot_closure.close_case, "actor case_id:id closed_on note")
    parsers = cc.leaves(
        group,
        cc.leaf("impact", "certificates and jobs in window", impact),
        cc.leaf("assess", "snapshot impact counts", assess, **transition),
        cc.leaf(
            "decide",
            "record risk decision",
            decide,
            actor=True,
            flags=("--decision", "--decided-on", "--note"),
        ),
        cc.leaf(
            "notify",
            "record notification",
            notify,
            actor=True,
            flags=("--channel", "--notified-on"),
        ),
        cc.leaf("link-nc", "link a nonconformance", link, actor=True),
        cc.leaf("raise-nc", "raise nonconformance", raise_nc, actor=True, flags=("--code",)),
        cc.leaf(
            "add-action",
            "add follow-up action",
            add,
            actor=True,
            flags=("--title", "--owner", "--due-on", "--created-on"),
        ),
        cc.leaf("complete-action", "mark action done", _finish("done"), **transition),
        cc.leaf("cancel-action", "mark cancelled", _finish("cancelled"), **transition),
        cc.leaf(
            "close", "close a finished case", close, actor=True, flags=("--closed-on", "--note")
        ),
        id_scoped=True,
    )
    parsers["link-nc"].add_argument("--nonconformance", type=int, required=True)
    cc.tables(
        group,
        cc.table(
            "overdue",
            "open actions past due",
            _overdue,
            "id case_code title owner due_on days_overdue",
            as_of=True,
        ),
        cc.table("summary", "cases by severity", _summary, "dimension bucket cases", as_of=True),
    )
