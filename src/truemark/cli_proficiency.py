"""Proficiency testing CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import proficiency, proficiency_report, proficiency_results
from truemark.nonconformances import parse_severity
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
    def record(store: Store, args: argparse.Namespace) -> object:
        return proficiency_results.record_result(
            store,
            actor=args.actor,
            round_id=args.round,
            participant_code=args.participant,
            value=args.value,
            uncertainty=args.uncertainty,
            reported_on=args.reported_on,
            participant_name=args.name or "",
            is_own_lab=args.own_lab,
        )

    parser = cc.add_leaf(
        group, "record", "record a participant result", cc.fields_handler(record), actor=True
    )
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--participant", required=True)
    parser.add_argument("--name")
    parser.add_argument("--value", required=True)
    parser.add_argument("--uncertainty", required=True)
    parser.add_argument("--reported-on", required=True)
    parser.add_argument("--own-lab", action="store_true")
    scored = cc.table_handler(
        lambda store, args: proficiency_results.scored_results(store, args.id),
        [
            "participant_code",
            "value",
            "uncertainty",
            "z_score",
            "en_number",
            "verdict",
            "en_satisfactory",
            "outlier",
        ],
    )
    cc.add_id_leaf(group, "scored", "scored results for a round", scored)
    corrective = cc.fields_handler(
        lambda store, args: proficiency_results.set_corrective_action(
            store, actor=args.actor, result_id=args.id, action=args.action
        )
    )
    parser = cc.add_id_leaf(group, "corrective", "set corrective action", corrective, actor=True)
    parser.add_argument("--action", required=True)

    def raise_nc(store: Store, args: argparse.Namespace) -> object:
        return proficiency_results.raise_nonconformance(
            store,
            actor=args.actor,
            result_id=args.id,
            job_id=args.job,
            code=args.code,
            opened_on=args.on,
            severity=parse_severity(args.severity),
        )

    parser = cc.add_id_leaf(
        group, "raise-nc", "raise NC from a PT result", cc.fields_handler(raise_nc), actor=True
    )
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--on", required=True)
    parser.add_argument("--severity", default="major")
    history = cc.table_handler(
        lambda store, args: proficiency_report.participant_history(store, args.participant),
        ["round_code", "measurand", "unit", "value", "z_score", "en_number", "verdict", "outlier"],
    )
    parser = cc.add_leaf(group, "history", "participant history across rounds", history)
    parser.add_argument("--participant", required=True)
    own = cc.table_handler(
        lambda store, args: proficiency_report.own_lab_history(store),
        ["round_code", "measurand", "unit", "value", "z_score", "en_number", "verdict", "outlier"],
    )
    cc.add_leaf(group, "own-history", "own lab PT history", own)
