"""Intermediate check CLI commands (the ``check`` group).

Plans target either a reference standard or an equipment asset,
which is why they get their own group instead of living under
``standard`` or ``asset``. Recording a result reports the computed
outcome and whether the target is quarantined afterwards, so the
operator sees the consequence without a second command.
"""

import argparse
from typing import Any

from truemark import check_plans, check_report, check_results
from truemark import cli_common as cc
from truemark.store import Store

Args = argparse.Namespace


def _create_plan(store: Store, args: Args) -> Any:
    return check_plans.create_plan(
        store,
        actor=args.actor,
        code=args.code,
        interval_days=args.interval_days,
        acceptance_limit=args.limit,
        unit=args.unit,
        method=args.method,
        starts_on=args.starts_on,
        standard_id=args.standard,
        asset_id=args.asset,
        note=args.note,
    )


def _record(store: Store, args: Args) -> Any:
    outcome = check_results.record_result(
        store,
        actor=args.actor,
        plan_id=args.plan,
        performed_on=args.on,
        measured=args.measured,
        expected=args.expected,
        note=args.note,
    )
    return {
        "result": outcome.result,
        "quarantined": outcome.quarantined,
        "released": outcome.released,
        "quarantine_id": outcome.quarantine_id,
    }


def _set_active(active: bool) -> Any:
    def handler(store: Store, args: Args) -> Any:
        return check_plans.set_plan_active(store, actor=args.actor, plan_id=args.id, active=active)

    return handler


def _summary(store: Store, args: Args) -> Any:
    return check_report.compliance_summary(
        store, as_of=cc.as_of_date(args), within_days=args.within_days
    )


def _due(store: Store, args: Args) -> Any:
    return check_report.due_checks(store, as_of=cc.as_of_date(args), within_days=args.within_days)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "check", "intermediate checks and quarantine")
    opts: dict[str, Any] = {"actor": True, "ids": ("--standard", "--asset")}
    opts.update(flags=("--code", "--limit", "--unit", "--method", "--starts-on"))
    opts["optional_flags"] = ("--note",)
    leaves = [cc.leaf("plan-create", "create a check plan", _create_plan, **opts)]
    opts = {"actor": True, "on": True, "required_ids": ("--plan",)}
    opts.update(flags=("--measured", "--expected"), optional_flags=("--note",))
    leaves.append(cc.leaf("record", "record a check result", _record, **opts))
    leaves.append(
        cc.leaf("summary", "check compliance headline", _summary, as_of=True, within_days=7)
    )
    parsers = cc.register_leaves(group, leaves)
    parsers["plan-create"].add_argument("--interval-days", type=int, required=True)
    plans = cc.producer(
        check_plans.list_plans, "standard_id:standard asset_id:asset active_only limit offset"
    )
    cols = "id code standard_id asset_id interval_days acceptance_limit unit active"
    opts = {"paged": True, "active_only": True, "ids": ("--standard", "--asset")}
    tables = [cc.table("plans", "list check plans", plans, cols, **opts)]
    cols = "plan_id code target last_pass_on due_on days_overdue state"
    tables.append(cc.table("due", "plans due or overdue", _due, cols, as_of=True, within_days=7))
    quarantines = cc.producer(check_results.list_quarantines, "status limit offset")
    cols = "id plan_id standard_id asset_id status opened_on opened_by released_by"
    tables.append(
        cc.table("quarantines", "quarantine register", quarantines, cols, paged=True, status=True)
    )
    trend = cc.producer(check_report.trend_report, "plan_id:plan")
    cols = (
        "plan_id code target results passes fails compliance_pct drift"
        " consecutive_fails quarantined"
    )
    tables.append(cc.table("trend", "drift and compliance per plan", trend, cols))
    parsers = cc.register_tables(group, tables)
    parsers["trend"].add_argument("--plan", type=int, help="only this plan id")
    show = cc.producer(check_plans.get_plan, "plan_id:id")
    id_leaves = [cc.leaf("plan-show", "show one check plan", show)]
    id_leaves.append(cc.leaf("plan-retire", "retire a check plan", _set_active(False), actor=True))
    id_leaves.append(cc.leaf("plan-activate", "revive a check plan", _set_active(True), actor=True))
    cc.register_leaves(group, id_leaves, id_scoped=True)
    results = cc.producer(check_results.list_results, "plan_id:id outcome")
    cols = "id performed_on performed_by measured expected deviation outcome"
    parsers = cc.register_tables(
        group, [cc.table("results", "results for a plan", results, cols)], id_scoped=True
    )
    parsers["results"].add_argument("--outcome", help="only pass or fail rows")
