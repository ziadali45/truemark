"""Internal audit and audit-finding CLI commands."""

import argparse

from truemark import audit_findings, audit_programme, audit_report, audits
from truemark import cli_common as cc
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "internal-audit", "internal audits")

    def create(store: Store, args: argparse.Namespace) -> object:
        return audits.create_audit(
            store,
            actor=args.actor,
            code=args.code,
            title=args.title,
            scope=args.scope,
            lead_auditor=args.lead_auditor,
            planned_on=args.planned_on,
            branch_id=args.branch,
        )

    parser = cc.add_create_leaf(
        group,
        "plan an internal audit",
        create,
        ("--code", "--title", "--scope", "--lead-auditor", "--planned-on"),
    )
    cc.add_id_arg(parser, "--branch")
    cc.add_listing_leaf(
        group,
        "list internal audits",
        lambda store, args: audits.list_audits(store, status=args.status, **cc.page_kwargs(args)),
        ["id", "code", "title", "lead_auditor", "planned_on", "status"],
        ("--status",),
    )
    cc.add_transition_leaf(
        group,
        "start",
        "start an audit",
        lambda store, args: audits.start_audit(
            store, actor=args.actor, audit_id=args.id, started_on=args.on
        ),
    )
    parser = cc.add_transition_leaf(
        group,
        "complete",
        "complete an audit",
        lambda store, args: audits.complete_audit(
            store,
            actor=args.actor,
            audit_id=args.id,
            completed_on=args.on,
            conclusion=args.conclusion,
        ),
    )
    parser.add_argument("--conclusion", required=True)
    summary = cc.fields_handler(
        lambda store, args: audit_report.audit_summary(store, args.id, as_of=cc.as_of_text(args))
    )
    parser = cc.add_id_leaf(group, "summary", "audit summary", summary)
    cc.add_as_of(parser)
    upcoming = cc.table_handler(
        lambda store, args: audit_report.upcoming_audits(
            store, as_of=cc.as_of_text(args), within_days=args.within_days
        ),
        ["code", "title", "lead_auditor", "planned_on", "days_until"],
    )
    parser = cc.add_leaf(group, "upcoming", "planned audits coming up", upcoming)
    cc.add_as_of(parser)
    cc.add_within_days(parser)
    programme = cc.fields_handler(
        lambda store, args: audit_programme.programme_completion(store, year=args.year)
    )
    parser = cc.add_leaf(group, "programme", "annual programme completion", programme)
    parser.add_argument("--year", type=int, required=True)
    ageing = cc.table_handler(
        lambda store, args: audit_programme.finding_ageing(store, as_of=cc.as_of_text(args)),
        ["code", "severity", "raised_on", "age_days", "bucket"],
    )
    parser = cc.add_leaf(group, "ageing", "open finding ageing", ageing)
    cc.add_as_of(parser)
    _register_findings(group)


def _register_findings(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    def raise_(store: Store, args: argparse.Namespace) -> object:
        return audit_findings.raise_finding(
            store,
            actor=args.actor,
            audit_id=args.audit,
            code=args.code,
            severity=args.severity,
            description=args.description,
            raised_on=args.on,
            clause=args.clause or "",
            evidence=args.evidence or "",
        )

    parser = cc.add_leaf(
        group, "raise-finding", "raise an audit finding", cc.fields_handler(raise_), actor=True
    )
    cc.add_id_arg(parser, "--audit", required=True)
    parser.add_argument("--severity", required=True, help="observation, minor or major")
    cc.add_flags(parser, ("--code", "--description"), ("--clause", "--evidence"))
    cc.add_on(parser)
    findings = cc.table_handler(
        lambda store, args: audit_findings.list_findings(
            store, audit_id=args.audit, status=args.status, **cc.page_kwargs(args)
        ),
        ["id", "code", "severity", "clause", "status", "raised_on", "description"],
    )
    parser = cc.add_leaf(group, "findings", "list audit findings", findings)
    cc.add_pagination(parser)
    cc.add_id_arg(parser, "--audit")
    cc.add_status_filter(parser)
    cc.add_transition_leaf(
        group,
        "close-finding",
        "close a finding",
        lambda store, args: audit_findings.close_finding(
            store, actor=args.actor, finding_id=args.id, closed_on=args.on, closure_note=args.note
        ),
        note_required=True,
    )
