"""Branch and inter-branch transfer CLI commands.

Branches scope technicians, standards and jobs to a site;
transfers move standards and instruments between sites with a
dispatch/receive trail. Unassigning is an assignment with no
branch, so the history stays in one shape.
"""

import argparse

from truemark import branches, branches_assign, branches_report, branches_transfers
from truemark import cli_common as cc


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "branch", "lab branches and sites")
    create_spec = "actor code name city? timezone? opened_on"
    create = cc.fields_handler(cc.producer(branches.create_branch, create_spec))
    cc.add_leaf(
        group,
        "create",
        "create a branch",
        create,
        actor=True,
        flags=("--code", "--name"),
        optional_flags=("--city", "--timezone", "--opened-on"),
    )
    listing = cc.table_handler(
        lambda store, args: branches.list_branches(
            store, active_only=args.active_only, **cc.page_kwargs(args)
        ),
        cc.cols("id code name city timezone active opened_on"),
    )
    cc.add_list_leaf(group, "list branches", listing, active_only=True)
    cc.add_show_leaf(group, "show one branch", branches.get_branch)

    activate = cc.producer(branches.set_branch_active, "actor branch_id:id active=true")
    deactivate = cc.producer(branches.set_branch_active, "actor branch_id:id active=false")
    cc.add_id_leaf(group, "activate", "activate a branch", cc.fields_handler(activate), actor=True)
    cc.add_id_leaf(
        group, "deactivate", "deactivate a branch", cc.fields_handler(deactivate), actor=True
    )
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
        produce = cc.producer(func, f"actor branch_id:branch {key}:id")
        parser = cc.add_id_leaf(
            group, verb, f"scope a {key[:-3]} to a branch", cc.fields_handler(produce), actor=True
        )
        parser.add_argument("--branch", type=int, help="branch id; omit to unassign")


def _register_reports(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    columns = cc.cols(
        "branch_code technicians standards open_jobs completed_jobs "
        "overdue_jobs open_job_value_cents transfers_in_transit"
    )
    summary = cc.fields_handler(
        lambda store, args: branches_report.branch_summary(
            store, args.id, as_of=cc.as_of_text(args)
        )
    )
    cc.add_id_leaf(group, "summary", "branch operating summary", summary, as_of=True)
    consolidation = cc.table_handler(
        lambda store, args: branches_report.consolidation(store, as_of=cc.as_of_text(args)),
        columns,
    )
    cc.add_leaf(group, "consolidation", "all branches plus unscoped", consolidation, as_of=True)
    overdue = cc.table_handler(
        lambda store, args: branches_report.overdue_transfers(
            store, as_of=cc.as_of_text(args), min_days=args.min_days
        ),
        cc.cols(
            "code entity_kind entity_code from_branch_code to_branch_code "
            "dispatched_on days_in_transit"
        ),
    )
    parser = cc.add_leaf(
        group, "overdue-transfers", "transfers long in transit", overdue, as_of=True
    )
    parser.add_argument("--min-days", type=int, default=3)


def _register_transfers(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "transfer", "inter-branch transfers")

    dispatch_spec = (
        "actor code standard_id:standard instrument_id:instrument"
        " from_branch_id:from_branch to_branch_id:to_branch dispatched_on expected_on notes?"
    )
    dispatch = cc.producer(branches_transfers.dispatch_transfer, dispatch_spec)

    cc.add_leaf(
        group,
        "dispatch",
        "dispatch a standard or instrument",
        cc.fields_handler(dispatch),
        actor=True,
        required_ids=("--from-branch", "--to-branch"),
        ids=("--standard", "--instrument"),
        flags=("--code", "--dispatched-on"),
        optional_flags=("--expected-on", "--notes"),
    )
    receive_spec = "actor transfer_id:id received_on condition~good notes?"
    receive = cc.fields_handler(cc.producer(branches_transfers.receive_transfer, receive_spec))
    cc.add_id_leaf(
        group,
        "receive",
        "receive a transfer",
        receive,
        actor=True,
        flags=("--received-on",),
        optional_flags=("--condition", "--notes"),
    )
    cancel_spec = "actor transfer_id:id reason?"
    cancel = cc.fields_handler(cc.producer(branches_transfers.cancel_transfer, cancel_spec))
    cc.add_id_leaf(
        group,
        "cancel",
        "cancel an in-transit transfer",
        cancel,
        actor=True,
        optional_flags=("--reason",),
    )
    listing = cc.table_handler(
        lambda store, args: branches_transfers.list_transfers(
            store, status=args.status, branch_id=args.branch, **cc.page_kwargs(args)
        ),
        cc.cols(
            "id code entity_kind from_branch_id to_branch_id status "
            "dispatched_on expected_on received_on"
        ),
    )
    cc.add_list_leaf(group, "list transfers", listing, status=True, ids=("--branch",))
    cc.add_show_leaf(group, "show one transfer", branches_transfers.get_transfer)
