"""Traceability chain and recall CLI commands (under ``standard``).

Chain links, out-of-tolerance findings and recall impact share
the standard group because they all start from one reference
standard. Intermediate-check quarantine is separate: it lives
under ``check`` and blocks use before a finding is ever needed.
"""

import argparse

from truemark import cli_common as cc
from truemark import (
    recall,
    recall_cases,
    recall_closure,
    recall_impact,
    recall_workflow,
    traceability,
)
from truemark.nonconformances import parse_severity
from truemark.standards import set_parent_standard
from truemark.store import Store


def _finding(store: Store, args: argparse.Namespace) -> object:
    return recall.record_finding(
        store,
        actor=args.actor,
        code=args.code,
        standard_id=args.standard,
        found_on=args.found_on,
        deviation=args.deviation,
        description=args.description,
    )


def _impact(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    report = recall_impact.impact(store, args.id)
    text = (
        f"finding {report.finding.code} on {report.standard_code}: "
        f"{len(report.certificates)} certificate(s), {len(report.jobs)} job(s), "
        f"customers: {', '.join(report.customers) or 'none'} "
        f"(window {report.window_start} to {report.window_end})"
    )
    return report, text


def _raise(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    severity = parse_severity(args.severity or "major")
    result = recall_impact.raise_nonconformances(
        store, actor=args.actor, finding_id=args.id, severity=severity
    )
    text = f"created {len(result.created)}, skipped {len(result.skipped_existing)} existing"
    return result, text


def register(standards: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    set_parent = cc.fields_handler(
        lambda store, args: set_parent_standard(
            store,
            actor=args.actor,
            standard_id=args.id,
            parent_id=None if args.clear else args.parent,
        )
    )
    parser = cc.add_id_leaf(
        standards, "set-parent", "link to the calibrating standard", set_parent, actor=True
    )
    parser.add_argument("--parent", type=int, help="parent standard id")
    parser.add_argument("--clear", action="store_true", help="make this standard a chain root")
    chain = cc.table_handler(
        lambda store, args: traceability.chain(store, args.id),
        cc.cols("depth code traceability_ref calibrated_on expires_on active is_root"),
    )
    cc.add_id_leaf(standards, "chain", "show the traceability chain to the root", chain)
    cc.add_leaf(
        standards,
        "finding",
        "record an out-of-tolerance finding",
        cc.fields_handler(_finding),
        actor=True,
        required_ids=("--standard",),
        flags=("--code", "--found-on", "--deviation", "--description"),
    )
    findings = cc.table_handler(
        lambda store, args: recall.list_findings(
            store, standard_id=args.standard, open_only=args.open_only
        ),
        cc.cols("id code standard_id found_on deviation status"),
    )
    parser = cc.add_leaf(
        standards, "findings", "list out-of-tolerance findings", findings, ids=("--standard",)
    )
    parser.add_argument("--open-only", action="store_true", help="hide closed findings")
    cc.add_id_leaf(standards, "impact", "recall impact of a finding", _impact)
    cc.add_id_leaf(
        standards,
        "raise-recall",
        "raise nonconformances for a finding",
        _raise,
        actor=True,
        optional_flags=("--severity",),
    )
    closing = cc.fields_handler(cc.producer(
        recall.close_finding, "actor finding_id:id closed_on resolution"))
    cc.add_id_leaf(
        standards,
        "close-finding",
        "close an out-of-tolerance finding",
        closing,
        actor=True,
        flags=("--closed-on", "--resolution"),
    )
    _register_recall(standards)


def _register_recall(standards: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Recall-case leaves: open from a finding, then per-party follow-up."""
    cc.register_leaves(standards, [
        cc.leaf("recall-open", "open a recall case from a finding",
                cc.producer(recall_cases.open_case,
                            "actor code finding_id:id opened_on:on due_on"),
                actor=True, on=True, flags=("--code", "--due-on")),
        cc.leaf("recall-show", "show one recall case",
                cc.producer(recall_cases.get_case, "case_id:id")),
        cc.leaf("recall-progress", "recall case progress counts",
                cc.producer(recall_closure.case_progress, "case_id:id")),
        cc.leaf("recall-notify", "record customer notification for a party",
                cc.producer(recall_workflow.notify_party,
                            "actor party_id:id notified_on:on channel"),
                actor=True, on=True, flags=("--channel",)),
        cc.leaf("recall-ack", "record customer acknowledgement for a party",
                cc.producer(recall_workflow.acknowledge_party,
                            "actor party_id:id acknowledged_on:on acknowledged_by:by"),
                actor=True, on=True, flags=("--by",)),
        cc.leaf("recall-return", "record return or disposition for a party",
                cc.producer(recall_workflow.record_return,
                            "actor party_id:id status on note?"),
                actor=True, on=True, note=True, flags=("--status",)),
        cc.leaf("recall-close", "close a recall case when all parties resolve",
                cc.producer(recall_closure.close_case,
                            "actor case_id:id closed_on:on resolution"),
                actor=True, on=True, flags=("--resolution",)),
    ], id_scoped=True)
    cc.register_tables(standards, [
        cc.table("recall-list", "list recall cases",
                 lambda store, args: recall_cases.list_cases(store, status=args.status),
                 "id code finding_id status opened_on due_on", status=True),
        cc.table("recall-customers", "open recall exposure per customer",
                 lambda store, args: recall_closure.customer_summary(store),
                 "customer_code open_cases parties outstanding unnotified"),
        cc.table("recall-overdue", "open recall cases past due",
                 lambda store, args: recall_closure.overdue_cases(
                     store, as_of=cc.as_of_date(args)),
                 "case_code due_on days_overdue parties outstanding unnotified",
                 as_of=True),
    ])
    cc.add_id_table_leaf(
        standards, "recall-parties", "affected parties of a recall case",
        lambda store, args: recall_cases.list_parties(store, args.id),
        cc.cols("id customer_code instrument_code job_code certificate_number"
                " notified_on acknowledged_on return_status"))
