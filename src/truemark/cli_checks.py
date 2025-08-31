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


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "check", "intermediate checks and quarantine")
    parser = cc.add_leaf(
        group,
        "plan-create",
        "create a check plan for a standard or asset",
        cc.fields_handler(_create_plan),
        actor=True,
        ids=("--standard", "--asset"),
        flags=("--code", "--limit", "--unit", "--method", "--starts-on"),
        optional_flags=("--note",),
    )
    parser.add_argument("--interval-days", type=int, required=True)
    cc.add_leaf(
        group,
        "plans",
        "list check plans",
        cc.table_handler(
            lambda store, args: check_plans.list_plans(
                store,
                standard_id=args.standard,
                asset_id=args.asset,
                active_only=args.active_only,
                **cc.page_kwargs(args),
            ),
            cc.cols("id code standard_id asset_id interval_days acceptance_limit unit active"),
        ),
        paged=True,
        active_only=True,
        ids=("--standard", "--asset"),
    )
    cc.add_id_leaf(
        group,
        "plan-show",
        "show one check plan",
        cc.fields_handler(lambda store, args: check_plans.get_plan(store, args.id)),
    )
    cc.add_id_leaf(
        group,
        "plan-retire",
        "retire a check plan",
        cc.fields_handler(_set_active(False)),
        actor=True,
    )
    cc.add_id_leaf(
        group,
        "plan-activate",
        "revive a retired check plan",
        cc.fields_handler(_set_active(True)),
        actor=True,
    )
    cc.add_leaf(
        group,
        "record",
        "record a check result (outcome computed)",
        cc.fields_handler(_record),
        actor=True,
        on=True,
        required_ids=("--plan",),
        flags=("--measured", "--expected"),
        optional_flags=("--note",),
    )
    results = cc.add_id_table_leaf(
        group,
        "results",
        "results for a plan, oldest first",
        lambda store, args: check_results.list_results(store, args.id, outcome=args.outcome),
        cc.cols("id performed_on performed_by measured expected deviation outcome"),
    )
    results.add_argument("--outcome", help="only pass or fail rows")
    cc.add_table_leaf(
        group,
        "due",
        "plans due or overdue, quarantined first by date",
        lambda store, args: check_report.due_checks(
            store, as_of=cc.as_of_date(args), within_days=args.within_days
        ),
        cc.cols("plan_id code target last_pass_on due_on days_overdue state"),
        as_of=True,
        within_days=7,
    )
    cc.add_leaf(
        group,
        "quarantines",
        "the quarantine register",
        cc.table_handler(
            lambda store, args: check_results.list_quarantines(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            cc.cols("id plan_id standard_id asset_id status opened_on opened_by released_by"),
        ),
        paged=True,
        status=True,
    )
    trend = cc.add_table_leaf(
        group,
        "trend",
        "drift and compliance per plan",
        lambda store, args: check_report.trend_report(store, plan_id=args.plan),
        cc.cols(
            "plan_id code target results passes fails compliance_pct drift "
            "consecutive_fails quarantined"
        ),
    )
    trend.add_argument("--plan", type=int, help="only this plan id")
    cc.add_leaf(
        group,
        "summary",
        "check compliance headline",
        cc.fields_handler(
            lambda store, args: check_report.compliance_summary(
                store, as_of=cc.as_of_date(args), within_days=args.within_days
            )
        ),
        as_of=True,
        within_days=7,
    )
