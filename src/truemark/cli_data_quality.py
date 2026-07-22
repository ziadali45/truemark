"""Data-quality CLI: rules over the register, runs, findings.

Start from `data-quality catalog` to see what a rule may
measure, bind checks with `data-quality rule-create`, and
preview with `data-quality preview` before the first
`data-quality evaluate` stores a run. Findings are worked
from the run snapshot: acknowledge to claim, resolve when
the data is fixed, waive with a reason when it is accepted.
"""

import argparse

from truemark import cli_common as cc
from truemark import data_quality as dq
from truemark import data_quality_findings as findings
from truemark import data_quality_pack as pack
from truemark import data_quality_remediation as remediation
from truemark import data_quality_report as report
from truemark import data_quality_suppressions as suppressions
from truemark import data_quality_workload as workload
from truemark.data_quality_checks import check_catalog

_CREATE = (
    "actor code entity_kind:entity check_kind:check severity~medium"
    " threshold_days:threshold#~0 created_on:on note?"
)
_RETUNE = "actor rule_id:id severity threshold_days:threshold# note"
_ID = "rule_id:id"
_FINDING = "actor finding_id:id on note"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "data-quality", "data quality rules and findings")
    cc.leaves(
        group,
        cc.leaf(
            "rule-create",
            "bind a catalogue check to a severity and threshold",
            cc.producer(dq.create_rule, _CREATE),
            actor=True,
            flags=("--code", "--entity", "--check"),
            optional_flags=("--severity", "--threshold", "--on", "--note"),
        ),
        cc.actor_leaf(
            "rule-activate",
            "include a rule in evaluation",
            cc.producer(dq.set_rule_active, "actor rule_id:id active=true"),
        ),
        cc.actor_leaf(
            "rule-deactivate",
            "exclude a rule from evaluation",
            cc.producer(dq.set_rule_active, "actor rule_id:id active=false"),
        ),
        cc.actor_leaf(
            "rule-retune",
            "change a rule severity or threshold",
            cc.producer(dq.retune_rule, _RETUNE),
            optional_flags=("--severity", "--threshold", "--note"),
        ),
        cc.show_leaf("rule-show", "show one data quality rule", cc.producer(dq.get_rule, _ID)),
    )
    cc.tables(
        group,
        cc.table(
            "catalog",
            "checks a rule may bind, by entity kind",
            cc.producer(check_catalog, ""),
            "entity_kind check_kind uses_threshold description",
        ),
        cc.table(
            "rules",
            "list data quality rules",
            cc.producer(dq.list_rules, "entity_kind:entity severity active_only limit offset"),
            "id code entity_kind check_kind severity threshold_days active",
            paged=True,
            active_only=True,
            optional_flags=("--entity", "--severity"),
        ),
        cc.table(
            "preview",
            "what one rule would flag, without storing a run",
            cc.producer(dq.preview_rule, "rule_id:id as_of@"),
            "entity_kind entity_id entity_code age_days detail",
            id_scoped=True,
            as_of=True,
        ),
    )
    _register_runs(group)


def _register_runs(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    cc.leaves(
        group,
        cc.leaf(
            "evaluate",
            "run every active rule and store the findings",
            cc.producer(dq.evaluate, "actor as_of:on run_on note?"),
            actor=True,
            optional_flags=("--on", "--run-on", "--note"),
        ),
        cc.show_leaf("run-show", "show one evaluation run", cc.producer(dq.get_run, "run_id:id")),
        cc.leaf(
            "summary",
            "finding counts for a run (latest by default)",
            cc.producer(report.run_summary, "run_id:run"),
            ids=("--run",),
        ),
        cc.show_leaf(
            "finding-show",
            "show one finding",
            cc.producer(findings.get_finding, "finding_id:id"),
        ),
        cc.actor_leaf(
            "acknowledge",
            "claim a finding for follow-up",
            cc.producer(findings.acknowledge_finding, _FINDING),
            flags=("--note",),
            optional_flags=("--on",),
        ),
        cc.actor_leaf(
            "resolve",
            "close a finding because the data was fixed",
            cc.producer(findings.resolve_finding, _FINDING),
            flags=("--note",),
            optional_flags=("--on",),
        ),
        cc.actor_leaf(
            "waive",
            "close a finding as accepted, with a reason",
            cc.producer(findings.waive_finding, _FINDING),
            flags=("--note",),
            optional_flags=("--on",),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "runs",
            "evaluation runs, newest first",
            cc.producer(dq.list_runs, "limit offset"),
            "id as_of run_on run_by rules_evaluated findings_count suppressed_count",
            paged=True,
        ),
        cc.table(
            "findings",
            "findings of one run, worst first",
            cc.producer(findings.run_findings, "run_id:id status severity limit offset"),
            "id rule_id entity_kind entity_code severity age_days status detail",
            id_scoped=True,
            status=True,
            paged=True,
            optional_flags=("--severity",),
        ),
        cc.table(
            "severity",
            "findings per severity for a run",
            cc.producer(report.severity_breakdown, "run_id:run"),
            "key findings open_findings oldest_age_days",
            ids=("--run",),
        ),
        cc.table(
            "entities",
            "findings per entity kind for a run",
            cc.producer(report.entity_breakdown, "run_id:run"),
            "key findings open_findings oldest_age_days",
            ids=("--run",),
        ),
        cc.table(
            "effectiveness",
            "per-rule yield across every run",
            cc.producer(report.rule_effectiveness, ""),
            "rule_code entity_kind check_kind severity runs findings open_findings resolution_pct",
        ),
        cc.table(
            "trend",
            "recent runs with finding-count movement",
            cc.producer(report.run_trend, ""),
            "run_id as_of rules_evaluated findings_count open_findings findings_delta",
        ),
        cc.table(
            "suppressions",
            "time-boxed finding suppressions",
            cc.producer(suppressions.list_suppressions, "rule_id:rule active_as_of limit offset"),
            "id rule_id entity_code reason suppressed_on until_on lifted_on",
            paged=True,
            ids=("--rule",),
            optional_flags=("--active-as-of",),
        ),
    )
    cc.leaves(
        group,
        cc.leaf(
            "suppress",
            "suppress one entity under a rule until a date",
            cc.producer(
                suppressions.suppress,
                "actor rule_id:rule entity_id:entity# entity_code:code reason on until_on:until",
            ),
            actor=True,
            required_ids=("--rule",),
            flags=("--entity", "--code", "--reason", "--until"),
            optional_flags=("--on",),
        ),
        cc.actor_leaf(
            "suppression-lift",
            "end a suppression early",
            cc.producer(suppressions.lift_suppression, "actor suppression_id:id on"),
            optional_flags=("--on",),
        ),
        cc.leaf(
            "rule-pack",
            "install the starter rule pack (idempotent)",
            cc.producer(pack.install_default_rules, "actor on"),
            actor=True,
            optional_flags=("--on",),
        ),
    )
    _register_remediation(group)


_QUEUE = "run_id:run severity entity_kind:entity limit#~50"
_BULK = "actor note run_id:run severity entity_kind:entity on limit#~50"


def _bulk(action: str) -> cc.LeafSpec:
    verb = "bulk-acknowledge" if action == "acknowledged" else "bulk-resolve"
    help_text = (
        "claim a filtered queue slice" if action == "acknowledged" else "resolve a queue slice"
    )
    produce = cc.producer(remediation.bulk_transition, f"{_BULK} action={action}")
    return cc.leaf(
        verb,
        help_text,
        produce,
        actor=True,
        flags=("--note",),
        ids=("--run",),
        optional_flags=("--severity", "--entity", "--on", "--limit"),
    )


def _register_remediation(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    cc.tables(
        group,
        cc.table(
            "queue",
            "open findings by remediation priority",
            cc.producer(remediation.remediation_queue, _QUEUE),
            "finding_id rule_code entity_kind entity_code severity status age_days priority_score",
            ids=("--run",),
            optional_flags=("--severity", "--entity", "--limit"),
        ),
        cc.table(
            "recurring",
            "same rule and entity across runs",
            cc.producer(remediation.recurring_findings, ""),
            "rule_code entity_kind entity_code runs_seen still_open latest_run_id",
        ),
        cc.table(
            "ageing",
            "open findings by age band",
            cc.producer(remediation.ageing_buckets, "run_id:run"),
            "bucket findings critical high",
            ids=("--run",),
        ),
    )
    cc.leaves(
        group,
        cc.leaf(
            "queue-summary",
            "remediation queue headline",
            cc.producer(remediation.queue_summary, "run_id:run"),
            ids=("--run",),
        ),
        _bulk("acknowledged"),
        _bulk("resolved"),
    )
    cc.add_table_leaf(
        group,
        "suppression-outlook",
        "suppressions expiring soon or expired unlifted",
        cc.producer(remediation.suppression_outlook, "as_of within_days:within#~30"),
        cc.cols("suppression_id rule_code entity_code until_on days_left state"),
        flags=("--as-of",),
        optional_flags=("--within",),
    )
    cc.add_table_leaf(
        group,
        "suppressions-by-rule",
        "suppression load per rule",
        cc.producer(remediation.suppressions_by_rule, "as_of"),
        cc.cols("rule_code active lifted expired_unlifted longest_days"),
        flags=("--as-of",),
    )
    cc.add_table_leaf(
        group,
        "rule-tuning",
        "keep, retune, escalate or review per rule",
        cc.producer(remediation.rule_tuning_advice, "as_of"),
        cc.cols("rule_code severity findings waived_pct open_findings advice"),
        flags=("--as-of",),
    )
    cc.add_table_leaf(
        group,
        "remediation-sla",
        "open findings against severity targets",
        cc.producer(remediation.remediation_sla, "as_of"),
        cc.cols("severity target_days open_findings breached breach_pct"),
        flags=("--as-of",),
    )
    cc.add_table_leaf(
        group,
        "entity-offenders",
        "records tripping the most rules",
        cc.producer(remediation.entity_offenders, "limit#~20"),
        cc.cols("entity_kind entity_code findings open_findings rules_tripped verdict"),
        optional_flags=("--limit",),
    )
    cc.add_table_leaf(
        group,
        "run-trend",
        "recent evaluation runs with deltas",
        cc.producer(remediation.run_trend, "limit#~10"),
        cc.cols("run_id evaluated_on findings open_findings delta_findings verdict"),
        optional_flags=("--limit",),
    )
    cc.add_table_leaf(
        group,
        "resolver-workload",
        "who carries remediation, and how they close it",
        cc.producer(workload.resolver_workload, ""),
        cc.cols("resolver claimed resolved waived waived_pct verdict"),
    )
    cc.add_table_leaf(
        group,
        "closure-velocity",
        "findings closed per week, fixed beside waived",
        cc.producer(workload.closure_velocity, "weeks#~8"),
        cc.cols("week_start resolved waived closed waived_pct verdict"),
        optional_flags=("--weeks",),
    )
    cc.add_table_leaf(
        group,
        "rule-age",
        "open finding age per rule, oldest first",
        cc.producer(remediation.rule_age_profile, ""),
        cc.cols("rule_code severity open_findings median_age_days verdict"),
    )
    cc.add_table_leaf(
        group,
        "severity-mix",
        "finding mix by severity, worst first",
        cc.producer(remediation.severity_mix, ""),
        cc.cols("severity findings open_findings open_pct verdict"),
    )
