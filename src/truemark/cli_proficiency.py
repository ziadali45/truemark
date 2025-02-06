"""Proficiency testing CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import proficiency, proficiency_report
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "pt", "proficiency testing rounds")

    def create(store: Store, args: argparse.Namespace) -> object:
        return proficiency.create_round(
            store,
            actor=args.actor,
            code=args.code,
            title=args.title,
            measurand=args.measurand,
            unit=args.unit,
            assigned_value=args.assigned_value,
            assigned_uncertainty=args.assigned_uncertainty,
            sigma_pt=args.sigma_pt,
            provider=args.provider or "",
            branch_id=args.branch,
        )

    parser = cc.add_leaf(
        group, "create", "create a PT round", cc.fields_handler(create), actor=True
    )
    for flag in (
        "--code",
        "--title",
        "--measurand",
        "--unit",
        "--assigned-value",
        "--assigned-uncertainty",
        "--sigma-pt",
    ):
        parser.add_argument(flag, required=True)
    parser.add_argument("--provider")
    parser.add_argument("--branch", type=int)
    listing = cc.table_handler(
        lambda store, args: proficiency.list_rounds(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        ["id", "code", "title", "measurand", "unit", "status", "assigned_value", "sigma_pt"],
    )
    parser = cc.add_list_leaf(group, "list PT rounds", listing)
    parser.add_argument("--status")
    show = cc.fields_handler(lambda store, args: proficiency.get_round(store, args.id))
    cc.add_id_leaf(group, "show", "show one PT round", show)
    opening = cc.fields_handler(
        lambda store, args: proficiency.open_round(
            store, actor=args.actor, round_id=args.id, opened_on=args.on
        )
    )
    parser = cc.add_id_leaf(group, "open", "open a PT round", opening, actor=True)
    parser.add_argument("--on", required=True)
    closing = cc.fields_handler(
        lambda store, args: proficiency.close_round(
            store, actor=args.actor, round_id=args.id, closed_on=args.on
        )
    )
    parser = cc.add_id_leaf(group, "close", "close a PT round", closing, actor=True)
    parser.add_argument("--on", required=True)
    summary = cc.fields_handler(
        lambda store, args: proficiency_report.round_summary(store, args.id)
    )
    cc.add_id_leaf(group, "summary", "PT round summary", summary)
    _register_results(group)


def _register_results(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    pass
