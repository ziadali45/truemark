"""Branch and inter-branch transfer CLI commands.

Branches scope technicians, standards and jobs to a site;
transfers move standards and instruments between sites with a
dispatch/receive trail. Unassigning is an assignment with no
branch, so the history stays in one shape.
"""

import argparse

from truemark import branches, branches_assign, branches_report, branches_transfers
from truemark import cli_common as cc
from truemark import transfer_pricing as tp
from truemark.money import parse_cents
from truemark.store import Store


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
    _register_pricing(group)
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


def _tp_rule_create(store: Store, args: argparse.Namespace) -> tp.TransferPriceRule:
    fee = parse_cents("fee", args.fee) if args.fee else 0
    return tp.create_rule(
        store,
        actor=args.actor,
        code=args.code,
        from_branch_id=args.from_branch,
        to_branch_id=args.to_branch,
        service_kind=args.kind,
        markup_bps=int(args.markup_bps),
        effective_on=args.on,
        fixed_fee_cents=fee,
        expires_on=args.expires_on,
        note=args.note,
    )


def _tp_charge(store: Store, args: argparse.Namespace) -> tp.TransferCharge:
    return tp.record_charge(
        store,
        actor=args.actor,
        code=args.code,
        service_kind=args.kind,
        from_branch_id=args.from_branch,
        to_branch_id=args.to_branch,
        charged_on=args.on,
        base_cents=parse_cents("base", args.base),
        job_id=args.job,
        note=args.note,
    )


def _register_pricing(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Transfer-pricing leaves: dated rules, charges, settlement."""
    cc.leaves(
        group,
        cc.leaf(
            "tp-rule-create",
            "create an inter-branch transfer price rule",
            _tp_rule_create,
            actor=True,
            on=True,
            note=True,
            required_ids=("--from-branch", "--to-branch"),
            flags=("--code", "--kind", "--markup-bps"),
            optional_flags=("--fee", "--expires-on"),
        ),
        cc.transition(
            "tp-rule-deactivate",
            "retire a transfer price rule",
            cc.producer(tp.deactivate_rule, "actor rule_id:id"),
            on=False,
        ),
        cc.leaf(
            "tp-charge",
            "issue an inter-branch calibration charge",
            _tp_charge,
            actor=True,
            on=True,
            note=True,
            required_ids=("--from-branch", "--to-branch"),
            ids=("--job",),
            flags=("--code", "--kind", "--base"),
        ),
        cc.transition(
            "tp-settle",
            "settle an issued transfer charge",
            cc.producer(tp.settle_charge, "actor charge_id:id on"),
        ),
        cc.transition(
            "tp-waive",
            "waive an issued transfer charge",
            cc.producer(tp.waive_charge, "actor charge_id:id on"),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "tp-rules",
            "list transfer price rules",
            lambda store, args: tp.list_rules(
                store,
                service_kind=args.kind,
                active_only=args.active_only,
                **cc.page_kwargs(args),
            ),
            "id code from_branch_id to_branch_id service_kind markup_bps"
            " fixed_fee_cents effective_on expires_on active",
            active_only=True,
            paged=True,
            optional_flags=("--kind",),
        ),
        cc.table(
            "tp-charges",
            "list inter-branch transfer charges",
            lambda store, args: tp.list_charges(store, status=args.status, **cc.page_kwargs(args)),
            "id code job_id from_branch_id to_branch_id service_kind"
            " base_cents markup_cents fee_cents total_cents status charged_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "tp-settlement",
            "transfer charge totals per route for a period",
            lambda store, args: tp.settlement_report(
                store, starts_on=args.starts_on, ends_on=args.ends_on
            ),
            "from_branch_code to_branch_code charges issued_cents"
            " settled_cents waived_cents outstanding_cents",
            flags=("--starts-on", "--ends-on"),
        ),
        cc.table(
            "tp-nets",
            "outstanding transfer money netted per branch pair",
            lambda store, args: tp.route_nets(
                store, starts_on=args.starts_on, ends_on=args.ends_on
            ),
            "branch_a_code branch_b_code a_owes_b_cents b_owes_a_cents net_cents net_payer_code",
            flags=("--starts-on", "--ends-on"),
        ),
    )
