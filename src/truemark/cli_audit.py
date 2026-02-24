"""Internal audit and audit-finding CLI commands."""

import argparse

from truemark import (
    audit_findings,
    audit_planning,
    audit_programme,
    audit_report,
    audit_schedule,
    audit_trends,
    audits,
)
from truemark import cli_common as cc


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "internal-audit", "internal audits")

    create = cc.producer(
        audits.create_audit, "actor code title scope lead_auditor planned_on branch_id:branch"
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
    start = cc.producer(audits.start_audit, "actor audit_id:id started_on:on")
    cc.add_transition_leaf(group, "start", "start an audit", start)
    complete = cc.producer(audits.complete_audit, "actor audit_id:id completed_on:on conclusion")
    parser = cc.add_transition_leaf(group, "complete", "complete an audit", complete)
    parser.add_argument("--conclusion", required=True)
    summary = cc.fields_handler(
        lambda store, args: audit_report.audit_summary(store, args.id, as_of=cc.as_of_text(args))
    )
    cc.add_id_leaf(group, "summary", "audit summary", summary, as_of=True)
    cc.add_table_leaf(
        group,
        "upcoming",
        "planned audits coming up",
        lambda store, args: audit_report.upcoming_audits(
            store, as_of=cc.as_of_text(args), within_days=args.within_days
        ),
        ["code", "title", "lead_auditor", "planned_on", "days_until"],
        as_of=True,
        within_days=90,
    )
    programme = cc.fields_handler(
        lambda store, args: audit_programme.programme_completion(store, year=args.year)
    )
    parser = cc.add_leaf(group, "programme", "annual programme completion", programme)
    parser.add_argument("--year", type=int, required=True)
    cc.add_table_leaf(
        group,
        "ageing",
        "open finding ageing",
        lambda store, args: audit_programme.finding_ageing(store, as_of=cc.as_of_text(args)),
        ["code", "severity", "raised_on", "age_days", "bucket"],
        as_of=True,
    )
    plan_spec = "actor year area clause? branch_id:branch risk owner first_planned_on"
    plan = cc.fields_handler(cc.producer(audit_planning.create_entry, plan_spec))
    parser = cc.add_leaf(
        group,
        "plan-entry",
        "plan a programme entry",
        plan,
        actor=True,
        flags=("--area", "--risk", "--owner", "--first-planned-on"),
        optional_flags=("--clause",),
    )
    parser.add_argument("--year", type=int, required=True)
    cc.add_id_arg(parser, "--branch")
    parser = cc.add_table_leaf(
        group,
        "coverage",
        "programme coverage by area",
        lambda store, args: audit_planning.coverage_report(
            store, year=args.year, as_of=cc.as_of_text(args)
        ),
        ["area", "clause", "risk", "planned_to_date", "planned_year", "completed", "uncovered"],
        as_of=True,
    )
    parser.add_argument("--year", type=int, required=True)
    schedule_spec = "actor entry_id:id planned_on code lead_auditor scheduled_on:on title?"
    schedule = cc.fields_handler(cc.producer(audit_schedule.schedule_entry, schedule_spec))
    cc.add_id_leaf(
        group,
        "programme-schedule",
        "schedule a programme date into an audit",
        schedule,
        actor=True,
        on=True,
        flags=("--planned-on", "--code", "--lead-auditor"),
        optional_flags=("--title",),
    )
    link_spec = "actor entry_id:id audit_id:audit planned_on linked_on:on"
    link = cc.fields_handler(cc.producer(audit_schedule.link_audit, link_spec))
    cc.add_id_leaf(
        group,
        "programme-link",
        "link an existing audit to a programme date",
        link,
        actor=True,
        on=True,
        required_ids=("--audit",),
        flags=("--planned-on",),
    )
    cc.add_id_table_leaf(
        group,
        "programme-outcomes",
        "programme date outcomes",
        lambda store, args: audit_schedule.programme_outcomes(store, args.id),
        ["planned_on", "audit_code", "status", "conclusion", "completed_on"],
    )
    sync = cc.fields_handler(cc.producer(audit_schedule.sync_entry, "actor entry_id:id"))
    cc.add_id_leaf(
        group, "programme-sync", "sync programme entry status from outcomes", sync, actor=True
    )
    _register_findings(group)


def _register_findings(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    raise_spec = "actor audit_id:audit code severity description raised_on:on clause? evidence?"
    raise_ = cc.producer(audit_findings.raise_finding, raise_spec)

    parser = cc.add_leaf(
        group,
        "raise-finding",
        "raise an audit finding",
        cc.fields_handler(raise_),
        actor=True,
        on=True,
    )
    cc.add_id_arg(parser, "--audit", required=True)
    parser.add_argument("--severity", required=True, help="observation, minor or major")
    cc.add_flags(parser, ("--code", "--description"), ("--clause", "--evidence"))
    findings = cc.table_handler(
        lambda store, args: audit_findings.list_findings(
            store, audit_id=args.audit, status=args.status, **cc.page_kwargs(args)
        ),
        ["id", "code", "severity", "clause", "status", "raised_on", "description"],
    )
    parser = cc.add_leaf(
        group, "findings", "list audit findings", findings, status=True, paged=True
    )
    cc.add_id_arg(parser, "--audit")
    close = cc.producer(
        audit_findings.close_finding, "actor finding_id:id closed_on:on closure_note:note"
    )
    cc.add_transition_leaf(group, "close-finding", "close a finding", close, note_required=True)
    _register_trends(group)


def _register_trends(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Recurrence, trend and escalation leaves as spec rows."""
    tables = cc.tables(
        group,
        cc.table(
            "finding-recurrence",
            "clauses failing repeatedly",
            lambda store, args: audit_trends.recurrence_report(
                store,
                as_of=cc.as_of_text(args),
                window_days=args.window_days,
                min_occurrences=args.min_occurrences,
            ),
            "clause occurrences audits_spanned open_count major_count"
            " repeat_after_closure level last_raised_on",
            as_of=True,
        ),
        cc.table(
            "clause-history",
            "every finding on one clause",
            lambda store, args: audit_trends.clause_history(
                store, clause=args.clause, as_of=cc.as_of_text(args)
            ),
            "finding_code audit_code severity status raised_on closed_on days_open",
            as_of=True,
            flags=("--clause",),
        ),
        cc.table(
            "finding-trend",
            "quarterly finding flow",
            lambda store, args: audit_trends.trend_report(
                store, as_of=cc.as_of_text(args), quarters=args.quarters
            ),
            "period raised majors closed median_days_to_close open_at_period_end major_share_pct",
            as_of=True,
        ),
        cc.table(
            "finding-escalations",
            "list recurrence escalations",
            lambda store, args: audit_trends.list_escalations(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            "id code clause level occurrences status raised_on note",
            status=True,
            paged=True,
        ),
        cc.table(
            "escalation-summary",
            "escalation load by level",
            lambda store, args: audit_trends.escalation_summary(store),
            "level escalations still_open repeat_after_closure oldest_open_on median_days_to_close",
        ),
    )
    tables["finding-recurrence"].add_argument("--window-days", type=int, default=730)
    tables["finding-recurrence"].add_argument("--min-occurrences", type=int, default=2)
    tables["finding-trend"].add_argument("--quarters", type=int, default=8)
    leaves = cc.leaves(
        group,
        cc.leaf(
            "finding-escalate",
            "escalate a recurring clause",
            lambda store, args: audit_trends.escalate_clause(
                store,
                actor=args.actor,
                code=args.code,
                clause=args.clause,
                raised_on=args.on,
                window_days=args.window_days,
                note=args.note or "",
            ),
            actor=True,
            on=True,
            note=True,
            flags=("--code", "--clause"),
        ),
        cc.leaf(
            "finding-escalation-transition",
            "acknowledge or close an escalation",
            lambda store, args: audit_trends.transition_escalation(
                store,
                actor=args.actor,
                escalation_id=args.id,
                target=args.target,
                on=args.on,
                note=args.note or "",
            ),
            actor=True,
            on=True,
            note=True,
            id_scoped=True,
        ),
    )
    leaves["finding-escalate"].add_argument("--window-days", type=int, default=730)
    leaves["finding-escalation-transition"].add_argument("--to", dest="target", required=True)
