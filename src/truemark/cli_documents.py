"""Controlled-document CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import documents, documents_approve, documents_report
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "document", "controlled documents")

    def create(store: Store, args: argparse.Namespace) -> object:
        return documents.create_document(
            store,
            actor=args.actor,
            code=args.code,
            title=args.title,
            kind=args.kind,
            owner=args.owner,
            created_on=args.created_on,
            review_interval_months=args.review_months,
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
    revision = cc.fields_handler(
        lambda store, args: documents.add_revision(
            store,
            actor=args.actor,
            document_id=args.id,
            summary=args.summary,
            created_on=args.created_on,
        )
    )
    cc.add_id_leaf(
        group,
        "revise",
        "add a draft revision",
        revision,
        actor=True,
        flags=("--summary", "--created-on"),
    )
    revisions = cc.table_handler(
        lambda store, args: documents_approve.list_revisions(store, args.id),
        ["id", "revision", "status", "author", "approved_by", "effective_on", "next_review_on"],
    )
    cc.add_id_leaf(group, "revisions", "list document revisions", revisions)
    parser = cc.add_transition_leaf(
        group,
        "approve",
        "approve a revision",
        lambda store, args: documents_approve.approve_revision(
            store,
            actor=args.actor,
            revision_id=args.id,
            approved_on=args.on,
            effective_on=args.effective_on,
        ),
    )
    parser.add_argument("--effective-on")
    cc.add_transition_leaf(
        group,
        "withdraw",
        "withdraw a revision",
        lambda store, args: documents_approve.withdraw_revision(
            store, actor=args.actor, revision_id=args.id
        ),
        on=False,
    )
    cc.add_transition_leaf(
        group,
        "obsolete",
        "mark a document obsolete",
        lambda store, args: documents_approve.mark_obsolete(
            store, actor=args.actor, document_id=args.id
        ),
        on=False,
    )
    cc.add_table_leaf(
        group,
        "review-due",
        "documents due for review",
        lambda store, args: documents_report.review_due(
            store, as_of=cc.as_of_text(args), within_days=args.within_days
        ),
        ["document_code", "title", "revision", "next_review_on", "days_until_review", "overdue"],
        as_of=True,
        within_days=90,
    )
