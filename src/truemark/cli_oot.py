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
    opts: dict[str, Any] = {"actor": True, "required_ids": ("--job",)}
    opts["flags"] = ("--code", "--opened-on")
    parsers = cc.register_leaves(group, [cc.leaf("open", "open a case", _open, **opts)])
    parsers["open"].add_argument("--lookback-days", type=int, help="impact window in days")
    cols = "id code job_id status severity worst_ratio failed_points opened_on"
    opts = {"paged": True, "status": True, "ids": ("--job",), "optional_flags": ("--severity",)}
    cc.register_tables(group, [cc.table("list", "list OOT cases", _list, cols, **opts)])
    cc.add_show_leaf(group, "show one OOT case", get_case)
    assessments = lambda store, args: oot_impact.list_assessments(store, args.id)  # noqa: E731
    actions = lambda store, args: oot_actions.list_actions(store, args.id, status=args.status)  # noqa: E731
    cols = "label nominal as_found deviation tolerance ratio excess unit"
    tables = [cc.table("points", "failed points, worst first", _points, cols)]
    cols = "id assessed_by assessed_on certificates_affected jobs_affected customers_affected note"
    tables.append(cc.table("assessments", "assessment snapshots", assessments, cols))
    cols = "id title owner due_on status completed_on"
    tables.append(cc.table("actions", "follow-up actions", actions, cols))
    parsers = cc.register_tables(group, tables, id_scoped=True)
    parsers["actions"].add_argument("--status", help="only actions in this status")
    impact = lambda store, args: oot_impact.impact(store, args.id)  # noqa: E731
    transition: dict[str, Any] = {"actor": True, "on": True, "note": True}
    leaves = [cc.leaf("impact", "certificates and jobs in window", impact)]
    leaves.append(cc.leaf("assess", "snapshot impact counts", _assess, **transition))
    flags: tuple[str, ...] = ("--decision", "--decided-on", "--note")
    leaves.append(cc.leaf("decide", "record risk decision", _decide, actor=True, flags=flags))
    flags = ("--channel", "--notified-on")
    leaves.append(cc.leaf("notify", "record notification", _notify, actor=True, flags=flags))
    leaves.append(cc.leaf("link-nc", "link a nonconformance", _link_nc, actor=True))
    leaves.append(
        cc.leaf("raise-nc", "raise nonconformance", _raise_nc, actor=True, flags=("--code",))
    )
    flags = ("--title", "--owner", "--due-on", "--created-on")
    leaves.append(
        cc.leaf("add-action", "add follow-up action", _add_action, actor=True, flags=flags)
    )
    leaves.append(cc.leaf("complete-action", "mark action done", _finish("done"), **transition))
    leaves.append(cc.leaf("cancel-action", "mark cancelled", _finish("cancelled"), **transition))
    flags = ("--closed-on", "--note")
    leaves.append(cc.leaf("close", "close a finished case", _close, actor=True, flags=flags))
    parsers = cc.register_leaves(group, leaves, id_scoped=True)
    parsers["link-nc"].add_argument("--nonconformance", type=int, required=True)
    overdue = lambda store, args: oot_actions.overdue_actions(store, as_of=cc.as_of_text(args))  # noqa: E731
    summary = lambda store, args: oot_report.case_summary(store, as_of=cc.as_of_text(args))  # noqa: E731
    cols = "id case_code title owner due_on days_overdue"
    tables = [cc.table("overdue", "open actions past due", overdue, cols, as_of=True)]
    tables.append(
        cc.table("summary", "cases by severity", summary, "dimension bucket cases", as_of=True)
    )
    cc.register_tables(group, tables)
