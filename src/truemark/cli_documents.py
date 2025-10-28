"""Controlled-document CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import documents, documents_approve, documents_chain, documents_report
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

    def decide(store: Store, args: argparse.Namespace) -> object:
        return documents_chain.decide_step(
            store,
            actor=args.actor,
            step_id=args.id,
            decision=args.decision,
            decided_on=args.on,
            comment=args.comment,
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
    cc.add_transition_leaf(
        group,
        "chain-cancel",
        "cancel an open approval chain",
        lambda store, args: documents_chain.cancel_chain(
            store, actor=args.actor, chain_id=args.id, cancelled_on=args.on
        ),
    )
    parser = cc.add_transition_leaf(
        group,
        "chain-reschedule",
        "move a chain's scheduled effective date",
        lambda store, args: documents_chain.reschedule_effective(
            store, actor=args.actor, chain_id=args.id, effective_on=args.effective_on
        ),
        on=False,
    )
    parser.add_argument("--effective-on", required=True)
    cc.add_table_leaf(
        group,
        "approvals-overdue",
        "approval steps past their due date",
        lambda store, args: documents_report.overdue_approvals(store, as_of=cc.as_of_text(args)),
        cc.cols(
            "document_code revision chain_id step_id position role assignee due_on days_overdue"
        ),
        as_of=True,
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
