"""Controlled-document CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import (
    document_sections,
    documents,
    documents_approval_report,
    documents_approve,
    documents_chain,
    documents_diff,
    documents_report,
)
from truemark.errors import ValidationError
from truemark.store import Store


def _parse_steps(specs: list[str]) -> list[tuple[str, str, str]]:
    steps: list[tuple[str, str, str]] = []
    for spec in specs:
        role, sep, rest = spec.partition(":")
        assignee, sep2, due = rest.rpartition(":")
        if not sep or not sep2 or not assignee:
            raise ValidationError(f"step must be role:assignee:YYYY-MM-DD, got {spec!r}")
        steps.append((role, assignee, due))
    return steps


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "document", "controlled documents")
    create = cc.producer(
        documents.create_document,
        "actor code title kind owner created_on review_interval_months:review_months",
    )
    parser = cc.add_create_leaf(
        group,
        "create a controlled document",
        create,
        ("--code", "--title", "--kind", "--owner", "--created-on"),
    )
    parser.add_argument("--review-months", type=int, default=12)
    cc.add_listing_leaf(
        group,
        "list controlled documents",
        lambda store, args: documents.list_documents(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        ["id", "code", "title", "kind", "owner", "status", "review_interval_months"],
        ("--status",),
    )
    revise = cc.producer(documents.add_revision, "actor document_id:id summary created_on")
    cc.add_id_leaf(
        group,
        "revise",
        "add a draft revision",
        cc.fields_handler(revise),
        actor=True,
        flags=("--summary", "--created-on"),
    )
    revisions = cc.table_handler(
        lambda store, args: documents_approve.list_revisions(store, args.id),
        ["id", "revision", "status", "author", "approved_by", "effective_on", "next_review_on"],
    )
    cc.add_id_leaf(group, "revisions", "list document revisions", revisions)
    approve = cc.producer(
        documents_approve.approve_revision, "actor revision_id:id approved_on:on effective_on?"
    )
    parser = cc.add_transition_leaf(group, "approve", "approve a revision", approve)
    parser.add_argument("--effective-on")
    withdraw = cc.producer(documents_approve.withdraw_revision, "actor revision_id:id")
    cc.add_transition_leaf(group, "withdraw", "withdraw a revision", withdraw, on=False)
    obsolete = cc.producer(documents_approve.mark_obsolete, "actor document_id:id")
    cc.add_transition_leaf(group, "obsolete", "mark a document obsolete", obsolete, on=False)

    def start_chain(store: Store, args: argparse.Namespace) -> object:
        return documents_chain.start_chain(
            store,
            actor=args.actor,
            revision_id=args.id,
            steps=_parse_steps(args.step),
            started_on=args.on,
            scheduled_effective_on=args.effective_on,
        )

    parser = cc.add_id_leaf(
        group,
        "chain-start",
        "route a draft revision through an approval chain",
        cc.fields_handler(start_chain),
        actor=True,
        on=True,
    )
    parser.add_argument(
        "--step", action="append", required=True, help="role:assignee:YYYY-MM-DD, repeatable"
    )
    parser.add_argument("--effective-on", help="scheduled effective date")
    cc.add_id_table_leaf(
        group,
        "chain-steps",
        "steps of one approval chain",
        lambda store, args: documents_chain.chain_steps(store, args.id),
        cc.cols("id position role assignee status due_on decided_by decided_on comment"),
    )
    decide = cc.producer(
        documents_chain.decide_step, "actor step_id:id decision decided_on:on comment?"
    )
    cc.add_id_leaf(
        group,
        "chain-decide",
        "approve or reject the current chain step",
        cc.fields_handler(decide),
        actor=True,
        on=True,
        flags=("--decision",),
        optional_flags=("--comment",),
    )
    cancel = cc.producer(documents_chain.cancel_chain, "actor chain_id:id cancelled_on:on")
    cc.add_transition_leaf(group, "chain-cancel", "cancel an open approval chain", cancel)
    reschedule = cc.producer(documents_chain.reschedule_effective, "actor chain_id:id effective_on")
    parser = cc.add_transition_leaf(
        group, "chain-reschedule", "move a chain's scheduled effective date", reschedule, on=False
    )
    parser.add_argument("--effective-on", required=True)
    cc.tables(
        group,
        cc.table(
            "approvals-overdue",
            "approval steps past their due date",
            lambda store, args: documents_report.overdue_approvals(
                store, as_of=cc.as_of_text(args)
            ),
            "document_code revision chain_id step_id position role assignee due_on days_overdue",
            as_of=True,
        ),
        cc.table(
            "review-due",
            "documents due for review",
            lambda store, args: documents_report.review_due(
                store, as_of=cc.as_of_text(args), within_days=args.within_days
            ),
            "document_code title revision next_review_on days_until_review overdue",
            as_of=True,
            within_days=90,
        ),
    )
    add_section = cc.producer(
        document_sections.add_section,
        "actor revision_id:id section_key title body position#?",
    )
    cc.leaves(
        group,
        cc.actor_leaf(
            "section-add",
            "add a section to a draft revision",
            add_section,
            flags=("--section-key", "--title", "--body"),
            optional_flags=("--position",),
        ),
        cc.actor_leaf(
            "section-remove",
            "remove a section from a draft revision",
            cc.producer(document_sections.remove_section, "actor revision_id:id section_key"),
            flags=("--section-key",),
        ),
        cc.actor_leaf(
            "section-copy",
            "seed a draft with another revision's sections",
            lambda store, ns: document_sections.copy_sections(
                store, actor=ns.actor, revision_id=ns.id, from_revision_id=int(ns.from_revision)
            ),
            flags=("--from-revision",),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "sections",
            "sections of one revision in reading order",
            lambda store, ns: document_sections.list_sections(store, ns.id),
            "position section_key title body",
            id_scoped=True,
        ),
        cc.table(
            "diff",
            "moving sections between two revisions",
            lambda store, ns: documents_diff.diff_rows(
                store, int(ns.from_revision), int(ns.to_revision)
            ),
            "section_key change old_title new_title old_words new_words word_delta",
            flags=("--from-revision", "--to-revision"),
        ),
        cc.table(
            "approval-workload",
            "pending approval steps per assignee",
            lambda store, ns: documents_approval_report.approval_workload(
                store, as_of=cc.as_of_text(ns)
            ),
            "assignee pending overdue oldest_due_on next_due_on",
            as_of=True,
        ),
        cc.table(
            "approval-aging",
            "pending approval steps by days past due",
            lambda store, ns: documents_approval_report.approval_aging(
                store, as_of=cc.as_of_text(ns)
            ),
            "bucket steps",
            as_of=True,
        ),
    )
    cc.leaves(
        group,
        cc.leaf(
            "diff-summary",
            "section change totals between two revisions",
            lambda store, ns: documents_diff.diff_revisions(
                store, int(ns.from_revision), int(ns.to_revision)
            )._replace(rows=()),
            flags=("--from-revision", "--to-revision"),
        ),
        cc.leaf(
            "approval-summary",
            "chain totals, rejection share and cycle days",
            lambda store, ns: documents_approval_report.approval_summary(
                store, as_of=cc.as_of_text(ns)
            ),
            as_of=True,
        ),
    )
