"""Complaint workflow CLI commands.

The command group mirrors the workflow states so an operator can
walk a complaint from receipt to closure without leaving the
group: receive, acknowledge, investigate, respond, then close or
reject. Ageing and summary are the management views over the
same records, and events exposes the audit trail per complaint.
Severity at receipt sets the response deadline, so the receive
command defaults to minor and expects the operator to raise it
when a result may already have reached the customer. Linking
the complaint to its job or certificate at receipt keeps the
investigation anchored to the work the customer is disputing,
rather than to a description typed from memory days later.
"""

import argparse

from truemark import cli_common as cc
from truemark import complaints_workflow as wf
from truemark.complaints import (
    complaint_ageing,
    complaint_summary,
    get_complaint,
    receive_complaint,
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "complaint", "customer complaints workflow")
    receive = cc.fields_handler(
        lambda store, args: receive_complaint(
            store,
            actor=args.actor,
            code=args.code,
            customer_id=args.customer,
            received_on=args.on,
            channel=args.channel,
            category=args.category,
            description=args.description,
            severity=args.severity,
            job_id=args.job,
            certificate_id=args.certificate,
            owner=args.owner,
        )
    )
    parser = cc.add_leaf(group, "receive", "record a customer complaint", receive, actor=True)
    cc.add_flags(parser, ("--code", "--channel", "--category", "--description"))
    cc.add_id_arg(parser, "--customer", required=True)
    cc.add_id_arg(parser, "--job")
    cc.add_id_arg(parser, "--certificate")
    parser.add_argument("--severity", default="minor")
    parser.add_argument("--owner")
    cc.add_on(parser)
    listing = cc.table_handler(
        lambda store, args: wf.list_complaints(
            store, status=args.status, customer_id=args.customer, **cc.page_kwargs(args)
        ),
        cc.cols("id code customer_id received_on category severity status response_due_on owner"),
    )
    parser = cc.add_list_leaf(group, "list complaints", listing)
    cc.add_id_arg(parser, "--customer")
    cc.add_status_filter(parser)
    cc.add_show_leaf(group, "show one complaint", get_complaint)
    parser = cc.add_transition_leaf(
        group,
        "acknowledge",
        "acknowledge a complaint",
        lambda store, args: wf.acknowledge_complaint(
            store, actor=args.actor, complaint_id=args.id, on=args.on, owner=args.owner
        ),
    )
    parser.add_argument("--owner")
    parser = cc.add_transition_leaf(
        group,
        "investigate",
        "start investigating a complaint",
        lambda store, args: wf.investigate_complaint(
            store, actor=args.actor, complaint_id=args.id, on=args.on, note=args.note
        ),
    )
    cc.add_note(parser)
    respond = cc.fields_handler(
        lambda store, args: wf.respond_complaint(
            store,
            actor=args.actor,
            complaint_id=args.id,
            on=args.on,
            response=args.response,
            root_cause=args.root_cause,
            corrective_action=args.corrective_action,
        )
    )
    parser = cc.add_transition_leaf(group, "respond", "respond to a complaint", respond)
    cc.add_flags(parser, ("--response", "--root-cause"))
    parser.add_argument("--corrective-action")
    close = cc.fields_handler(
        lambda store, args: wf.close_complaint(
            store,
            actor=args.actor,
            complaint_id=args.id,
            on=args.on,
            corrective_action=args.corrective_action,
            satisfaction=args.satisfaction,
        )
    )
    parser = cc.add_transition_leaf(group, "close", "close a responded complaint", close)
    parser.add_argument("--corrective-action")
    parser.add_argument("--satisfaction", type=int)
    reject = cc.fields_handler(
        lambda store, args: wf.reject_complaint(
            store, actor=args.actor, complaint_id=args.id, on=args.on, reason=args.reason
        )
    )
    parser = cc.add_transition_leaf(group, "reject", "reject a complaint", reject)
    cc.add_flags(parser, ("--reason",))
    events = cc.table_handler(
        lambda store, args: wf.list_complaint_events(store, args.id),
        cc.cols("id kind occurred_on recorded_by note"),
    )
    cc.add_id_leaf(group, "events", "complaint event history", events)
    ageing = cc.table_handler(
        lambda store, args: complaint_ageing(store, as_of=cc.as_of_date(args)),
        cc.cols(
            "complaint_code severity status received_on response_due_on age_days days_overdue owner"
        ),
    )
    parser = cc.add_leaf(group, "ageing", "open complaints by overdue days", ageing)
    cc.add_as_of(parser)
    summary = cc.fields_handler(
        lambda store, args: complaint_summary(
            store, since=cc.date_range(args)[0], until=cc.date_range(args)[1]
        )
    )
    parser = cc.add_leaf(group, "summary", "complaint summary for a period", summary)
    cc.add_date_range(parser)
