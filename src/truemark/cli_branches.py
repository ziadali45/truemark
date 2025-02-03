"""Branch and inter-branch transfer CLI commands."""

import argparse
from collections.abc import Callable
from datetime import date

from truemark import branches, branches_assign, branches_report, branches_transfers
from truemark import cli_common as cc
from truemark.branches_assign import BranchAssignment
from truemark.store import Store


def _today(args: argparse.Namespace) -> str:
    return str(args.as_of or date.today().isoformat())


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "branch", "lab branches and sites")
    create = cc.fields_handler(
        lambda store, args: branches.create_branch(
            store,
            actor=args.actor,
            code=args.code,
            name=args.name,
            city=args.city or "",
            timezone=args.timezone or "",
            opened_on=args.opened_on,
        )
    )
    parser = cc.add_leaf(group, "create", "create a branch", create, actor=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--city")
    parser.add_argument("--timezone")
    parser.add_argument("--opened-on")
    listing = cc.table_handler(
        lambda store, args: branches.list_branches(
            store, active_only=args.active_only, **cc.page_kwargs(args)
        ),
        ["id", "code", "name", "city", "timezone", "active", "opened_on"],
    )
    parser = cc.add_list_leaf(group, "list branches", listing)
    parser.add_argument("--active-only", action="store_true")
    show = cc.fields_handler(lambda store, args: branches.get_branch(store, args.id))
    cc.add_id_leaf(group, "show", "show one branch", show)

    def activation(flag: bool) -> cc.Handler:
        def produce(store: Store, args: argparse.Namespace) -> object:
            return branches.set_branch_active(
                store, actor=args.actor, branch_id=args.id, active=flag
            )

        return cc.fields_handler(produce)

    cc.add_id_leaf(group, "activate", "activate a branch", activation(True), actor=True)
    cc.add_id_leaf(group, "deactivate", "deactivate a branch", activation(False), actor=True)
    _register_assign(group)
    _register_reports(group)
    _register_transfers(subparsers)


def _register_assign(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    targets = (
        ("assign-technician", branches_assign.assign_technician_branch, "technician_id"),
        ("assign-standard", branches_assign.assign_standard_branch, "standard_id"),
        ("assign-job", branches_assign.assign_job_branch, "job_id"),
    )
    for verb, func, key in targets:

        def produce(
            store: Store,
            args: argparse.Namespace,
            func: Callable[..., BranchAssignment] = func,
            key: str = key,
        ) -> object:
            return func(store, actor=args.actor, branch_id=args.branch, **{key: args.id})

        parser = cc.add_id_leaf(
            group, verb, f"scope a {key[:-3]} to a branch", cc.fields_handler(produce), actor=True
        )
        parser.add_argument("--branch", type=int, help="branch id; omit to unassign")


def _register_reports(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    columns = [
        "branch_code",
        "technicians",
        "standards",
        "open_jobs",
        "completed_jobs",
        "overdue_jobs",
        "open_job_value_cents",
        "transfers_in_transit",
    ]
    summary = cc.fields_handler(
        lambda store, args: branches_report.branch_summary(store, args.id, as_of=_today(args))
    )
    parser = cc.add_id_leaf(group, "summary", "branch operating summary", summary)
    parser.add_argument("--as-of")
    consolidation = cc.table_handler(
        lambda store, args: branches_report.consolidation(store, as_of=_today(args)), columns
    )
    parser = cc.add_leaf(group, "consolidation", "all branches plus unscoped", consolidation)
    parser.add_argument("--as-of")
    overdue = cc.table_handler(
        lambda store, args: branches_report.overdue_transfers(
            store, as_of=_today(args), min_days=args.min_days
        ),
        [
            "code",
            "entity_kind",
            "entity_code",
            "from_branch_code",
            "to_branch_code",
            "dispatched_on",
            "days_in_transit",
        ],
    )
    parser = cc.add_leaf(group, "overdue-transfers", "transfers long in transit", overdue)
    parser.add_argument("--as-of")
    parser.add_argument("--min-days", type=int, default=3)


def _register_transfers(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "transfer", "inter-branch transfers")

    def dispatch(store: Store, args: argparse.Namespace) -> object:
        return branches_transfers.dispatch_transfer(
            store,
            actor=args.actor,
            code=args.code,
            standard_id=args.standard,
            instrument_id=args.instrument,
            from_branch_id=args.from_branch,
            to_branch_id=args.to_branch,
            dispatched_on=args.dispatched_on,
            expected_on=args.expected_on,
            notes=args.notes or "",
        )

    parser = cc.add_leaf(
        group,
        "dispatch",
        "dispatch a standard or instrument",
        cc.fields_handler(dispatch),
        actor=True,
    )
    parser.add_argument("--code", required=True)
    parser.add_argument("--standard", type=int)
    parser.add_argument("--instrument", type=int)
    parser.add_argument("--from-branch", type=int, required=True)
    parser.add_argument("--to-branch", type=int, required=True)
    parser.add_argument("--dispatched-on", required=True)
    parser.add_argument("--expected-on")
    parser.add_argument("--notes")
    receive = cc.fields_handler(
        lambda store, args: branches_transfers.receive_transfer(
            store,
            actor=args.actor,
            transfer_id=args.id,
            received_on=args.received_on,
            condition=args.condition,
            notes=args.notes or "",
        )
    )
    parser = cc.add_id_leaf(group, "receive", "receive a transfer", receive, actor=True)
    parser.add_argument("--received-on", required=True)
    parser.add_argument("--condition", default="good")
    parser.add_argument("--notes")
    cancel = cc.fields_handler(
        lambda store, args: branches_transfers.cancel_transfer(
            store, actor=args.actor, transfer_id=args.id, reason=args.reason or ""
        )
    )
    parser = cc.add_id_leaf(group, "cancel", "cancel an in-transit transfer", cancel, actor=True)
    parser.add_argument("--reason")
    listing = cc.table_handler(
        lambda store, args: branches_transfers.list_transfers(
            store, status=args.status, branch_id=args.branch, **cc.page_kwargs(args)
        ),
        [
            "id",
            "code",
            "entity_kind",
            "from_branch_id",
            "to_branch_id",
            "status",
            "dispatched_on",
            "expected_on",
            "received_on",
        ],
    )
    parser = cc.add_list_leaf(group, "list transfers", listing)
    parser.add_argument("--status")
    parser.add_argument("--branch", type=int)
    show = cc.fields_handler(lambda store, args: branches_transfers.get_transfer(store, args.id))
    cc.add_id_leaf(group, "show", "show one transfer", show)
