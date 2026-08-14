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
from truemark import complaints_analytics as analytics
from truemark import complaints_taxonomy as tax
from truemark import complaints_workflow as wf
from truemark.complaints import (
    complaint_ageing,
    complaint_summary,
    get_complaint,
    receive_complaint,
)
from truemark.store import Store


def _summary(store: Store, args: argparse.Namespace) -> dict[str, object]:
    start, end = cc.date_range(args)
    return complaint_summary(store, since=start, until=end)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "complaint", "customer complaints workflow")
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "receive",
                "record a customer complaint",
                cc.producer(
                    receive_complaint,
                    "actor code customer_id:customer received_on:on channel category"
                    " description severity job_id:job certificate_id:certificate owner",
                ),
                actor=True,
                on=True,
                required_ids=("--customer",),
                ids=("--job", "--certificate"),
                flags=("--code", "--channel", "--category", "--description"),
            ),
            cc.transition(
                "acknowledge",
                "acknowledge a complaint",
                cc.producer(wf.acknowledge_complaint, "actor complaint_id:id on owner"),
            ),
            cc.transition(
                "investigate",
                "start investigating a complaint",
                cc.producer(wf.investigate_complaint, "actor complaint_id:id on note"),
                note=True,
            ),
            cc.transition(
                "respond",
                "respond to a complaint",
                cc.producer(
                    wf.respond_complaint,
                    "actor complaint_id:id on response root_cause corrective_action",
                ),
                flags=("--response", "--root-cause"),
            ),
            cc.transition(
                "close",
                "close a responded complaint",
                cc.producer(
                    wf.close_complaint, "actor complaint_id:id on corrective_action satisfaction"
                ),
            ),
            cc.transition(
                "reject",
                "reject a complaint",
                cc.producer(wf.reject_complaint, "actor complaint_id:id on reason"),
                flags=("--reason",),
            ),
            cc.leaf("summary", "complaint summary for a period", _summary),
            cc.transition(
                "classify",
                "classify a complaint root cause",
                cc.producer(
                    tax.classify_complaint,
                    "actor complaint_id:id root_cause_category:category subcategory"
                    " classified_on:on rationale",
                ),
                flags=("--category", "--subcategory"),
            ),
            cc.leaf(
                "classification",
                "show a complaint root-cause classification",
                cc.producer(tax.get_classification, "complaint_id:id"),
                id_scoped=True,
            ),
            cc.leaf(
                "taxonomy-summary",
                "root-cause category totals for a period",
                cc.producer(tax.taxonomy_summary, "since:start! until:end!"),
            ),
        ],
    )
    parsers["classify"].add_argument("--rationale")
    cc.add_date_range(parsers["taxonomy-summary"])
    parsers["receive"].add_argument("--severity", default="minor")
    parsers["receive"].add_argument("--owner")
    parsers["acknowledge"].add_argument("--owner")
    parsers["respond"].add_argument("--corrective-action")
    parsers["close"].add_argument("--corrective-action")
    parsers["close"].add_argument("--satisfaction", type=int)
    cc.add_date_range(parsers["summary"])
    cc.add_show_leaf(group, "show one complaint", get_complaint)
    tables = cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list complaints",
                cc.producer(wf.list_complaints, "status customer_id:customer limit offset"),
                "id code customer_id received_on category severity status response_due_on owner",
                status=True,
                paged=True,
                ids=("--customer",),
            ),
            cc.table(
                "events",
                "complaint event history",
                cc.producer(wf.list_complaint_events, "complaint_id:id"),
                "id kind occurred_on recorded_by note",
                id_scoped=True,
            ),
            cc.table(
                "ageing",
                "open complaints by overdue days",
                cc.producer(complaint_ageing, "as_of!"),
                "complaint_code severity status received_on response_due_on"
                " age_days days_overdue owner",
                as_of=True,
            ),
            cc.table(
                "taxonomy",
                "root-cause categories and subcategories",
                cc.producer(tax.taxonomy_catalog, ""),
                "root_cause_category subcategory",
            ),
            cc.table(
                "trend",
                "root-cause trend by receipt month",
                cc.producer(tax.classification_trend, "since:start! until:end!"),
                "period root_cause_category subcategory complaints share_pct",
            ),
            cc.table(
                "unclassified",
                "complaints missing a root-cause classification",
                cc.producer(tax.unclassified_complaints, ""),
                "complaint_id complaint_code status severity received_on",
            ),
            cc.table(
                "pace",
                "acknowledgement and response pace per severity",
                cc.producer(analytics.response_pace, ""),
                "severity complaints acknowledged median_ack_days responded"
                " median_response_days on_time_pct verdict",
            ),
            cc.table(
                "owners",
                "open complaint queue per owner",
                cc.producer(analytics.owner_load, "as_of@"),
                "owner open_complaints overdue_responses critical_open closed"
                " median_close_days risk",
                as_of=True,
            ),
            cc.table(
                "repeats",
                "customers who complained more than once",
                cc.producer(analytics.repeat_customers, "minimum#~2"),
                "customer_id complaints open_complaints critical categories latest_on verdict",
                optional_flags=("--minimum",),
            ),
            cc.table(
                "channels",
                "complaint channel mix and pace",
                cc.producer(analytics.channel_mix, ""),
                "channel complaints share_pct critical median_response_days verdict",
            ),
            cc.table(
                "satisfaction",
                "closure satisfaction per category",
                cc.producer(analytics.satisfaction_profile, ""),
                "category closed scored mean_satisfaction low_scores verdict",
            ),
            cc.table(
                "breach-queue",
                "response deadlines near or past",
                cc.producer(analytics.breach_queue, "as_of@ within_days#~3"),
                "code severity owner response_due_on days_left status action",
                as_of=True,
                optional_flags=("--within-days",),
            ),
            cc.table(
                "category-pace",
                "complaint volume and closure pace per category",
                cc.producer(analytics.category_pace, ""),
                "category complaints open_complaints median_close_days critical verdict",
            ),
        ],
    )
    cc.add_date_range(tables["trend"])
