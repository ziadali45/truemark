"""Data review CLI: second-person check of calibration readings."""

import argparse
from collections.abc import Callable

from truemark import cli_common as cc
from truemark.data_review_checklist import review_checklist as checklist
from truemark.data_review_decide import approve_review, reject_review, request_changes
from truemark.data_review_findings import add_finding, list_findings, resolve_finding
from truemark.data_review_report import pending_queue, review_stats, reviewer_workload
from truemark.data_reviews import DataReview, get_review, list_reviews, submit_review


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "data-review", "second-person review of job data")
    submit = cc.fields_handler(
        lambda s, a: submit_review(
            s, actor=a.actor, job_id=a.id, reviewer=a.reviewer, on=a.on, note=a.note
        )
    )
    cc.add_id_leaf(
        group,
        "submit",
        "submit an awaiting-review job to a reviewer",
        submit,
        actor=True,
        on=True,
        note=True,
        flags=("--reviewer",),
    )
    listing = cc.add_listing_leaf(
        group,
        "list data reviews",
        lambda s, a: list_reviews(
            s, status=a.status, reviewer=a.reviewer, job_id=a.job, **cc.page_kwargs(a)
        ),
        cc.cols("id job_id submitted_by submitted_on reviewer status decided_by decided_on"),
        filter_flags=("--status", "--reviewer"),
    )
    cc.add_id_arg(listing, "--job")
    cc.add_show_leaf(group, "show one data review", get_review)
    check = cc.fields_handler(
        lambda s, a: checklist(s, a.id, on=cc.as_of_date(a) if a.as_of else None)
    )
    cc.add_id_leaf(group, "checklist", "computed approval checklist", check, as_of=True)
    cc.add_transition_leaf(
        group,
        "approve",
        "approve a pending review (checklist must pass)",
        lambda s, a: approve_review(s, actor=a.actor, review_id=a.id, on=a.on, note=a.note),
        note=True,
    )
    _send_back_leaf(group, "reject", "reject the data; job returns to in_progress", reject_review)
    _send_back_leaf(
        group, "request-changes", "request corrections; job returns to in_progress", request_changes
    )
    _findings_and_reports(group)


def _send_back_leaf(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
    verb: str,
    text: str,
    decide: Callable[..., DataReview],
) -> None:
    leaf = cc.add_transition_leaf(
        group,
        verb,
        text,
        lambda s, a: decide(s, actor=a.actor, review_id=a.id, on=a.on, reason=a.reason),
    )
    cc.add_flags(leaf, ("--reason",))


def _findings_and_reports(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    finding = cc.fields_handler(
        lambda s, a: add_finding(
            s,
            actor=a.actor,
            review_id=a.id,
            category=a.category,
            severity=a.severity,
            detail=a.detail,
            on=a.on,
        )
    )
    cc.add_id_leaf(
        group,
        "add-finding",
        "raise a finding on a pending review",
        finding,
        actor=True,
        on=True,
        flags=("--category", "--severity", "--detail"),
    )
    cc.add_id_table_leaf(
        group,
        "findings",
        "findings raised on a review",
        lambda s, a: list_findings(s, a.id),
        cc.cols("id category severity detail raised_by raised_on resolved_by resolution"),
    )
    resolve = cc.fields_handler(
        lambda s, a: resolve_finding(
            s, actor=a.actor, finding_id=a.id, resolution=a.resolution, on=a.on
        )
    )
    cc.add_id_leaf(
        group,
        "resolve-finding",
        "resolve a finding (not by its raiser)",
        resolve,
        actor=True,
        on=True,
        flags=("--resolution",),
    )
    queue = cc.add_table_leaf(
        group,
        "queue",
        "pending reviews oldest first with waiting age",
        lambda s, a: pending_queue(s, as_of=cc.as_of_text(a), reviewer=a.reviewer),
        cc.cols("review_id job_code submitted_by reviewer submitted_on age_days waiting_band"),
        as_of=True,
    )
    queue.add_argument("--reviewer")
    cc.add_table_leaf(
        group,
        "workload",
        "pending and decided reviews per reviewer",
        lambda s, a: reviewer_workload(s),
        cc.cols("reviewer pending decided approved sent_back avg_turnaround_days"),
    )
    stats = cc.fields_handler(lambda s, a: review_stats(s, as_of=cc.as_of_text(a)))
    cc.add_leaf(group, "stats", "approval rate and decision turnaround", stats, as_of=True)
