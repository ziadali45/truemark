"""Proficiency testing CLI commands.

Rounds score participant results with z-scores and En numbers;
the lab's own history and corrective actions for poor scores
are tracked alongside the round register.
"""

import argparse

from truemark import cli_common as cc
from truemark import (
    proficiency,
    proficiency_analytics,
    proficiency_performance,
    proficiency_report,
    proficiency_results,
)
from truemark.nonconformances import parse_severity
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "pt", "proficiency testing rounds")

    create = cc.producer(
        proficiency.create_round,
        "actor code title measurand unit assigned_value assigned_uncertainty"
        " sigma_pt provider? branch_id:branch")
    parser = cc.add_leaf(
        group,
        "create",
        "create a PT round",
        cc.fields_handler(create),
        actor=True,
        flags=(
            "--code",
            "--title",
            "--measurand",
            "--unit",
            "--assigned-value",
            "--assigned-uncertainty",
            "--sigma-pt",
        ),
        optional_flags=("--provider",),
    )
    cc.add_id_arg(parser, "--branch")
    listing = cc.table_handler(
        lambda store, args: proficiency.list_rounds(
            store, status=args.status, **cc.page_kwargs(args)
        ),
        cc.cols("id code title measurand unit status assigned_value sigma_pt"),
    )
    cc.add_list_leaf(group, "list PT rounds", listing, status=True)
    cc.add_show_leaf(group, "show one PT round", proficiency.get_round)
    cc.register_leaves(group, [
        cc.leaf("open", "open a PT round",
                cc.producer(proficiency.open_round, "actor round_id:id opened_on:on"),
                actor=True, on=True),
        cc.leaf("close", "close a PT round",
                cc.producer(proficiency.close_round, "actor round_id:id closed_on:on"),
                actor=True, on=True),
        cc.leaf("summary", "PT round summary",
                cc.producer(proficiency_report.round_summary, "round_id:id")),
    ], id_scoped=True)
    _register_results(group)


def _register_results(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    record = cc.producer(
        proficiency_results.record_result,
        "actor round_id:round participant_code:participant value uncertainty"
        " reported_on participant_name:name? is_own_lab:own_lab")
    parser = cc.add_leaf(
        group,
        "record",
        "record a participant result",
        cc.fields_handler(record),
        actor=True,
        required_ids=("--round",),
        flags=("--participant", "--value", "--uncertainty", "--reported-on"),
        optional_flags=("--name",),
    )
    parser.add_argument("--own-lab", action="store_true")
    scored = cc.table_handler(
        lambda store, args: proficiency_results.scored_results(store, args.id),
        cc.cols(
            "participant_code value uncertainty z_score en_number verdict en_satisfactory outlier"
        ),
    )
    cc.add_id_leaf(group, "scored", "scored results for a round", scored)
    corrective = cc.fields_handler(cc.producer(
        proficiency_results.set_corrective_action, "actor result_id:id action"))
    cc.add_id_leaf(
        group, "corrective", "set corrective action", corrective, actor=True, flags=("--action",)
    )

    def raise_nc(store: Store, args: argparse.Namespace) -> object:
        return proficiency_results.raise_nonconformance(
            store,
            actor=args.actor,
            result_id=args.id,
            job_id=args.job,
            code=args.code,
            opened_on=args.on,
            severity=parse_severity(args.severity or "major"),
        )

    cc.add_id_leaf(
        group,
        "raise-nc",
        "raise NC from a PT result",
        cc.fields_handler(raise_nc),
        actor=True,
        on=True,
        required_ids=("--job",),
        flags=("--code",),
        optional_flags=("--severity",),
    )
    history_columns = "round_code measurand unit value z_score en_number verdict outlier"
    performance_columns = (
        "group measurand unit rounds satisfactory questionable unsatisfactory"
        " satisfactory_pct mean_z mean_abs_en worst_abs_z")
    cc.register_tables(group, [
        cc.table("history", "participant history across rounds",
                 lambda store, args: proficiency_report.participant_history(
                     store, args.participant),
                 history_columns, flags=("--participant",)),
        cc.table("own-history", "own lab PT history",
                 lambda store, args: proficiency_report.own_lab_history(store),
                 history_columns),
        cc.table("trend", "own-lab z/En trend per parameter",
                 lambda store, args: proficiency_analytics.parameter_trend(
                     store, measurand=args.measurand),
                 "measurand unit round_code provider z_score en_number verdict"
                 " delta_z rolling_mean_z", optional_flags=("--measurand",)),
        cc.table("bias", "own-lab bias and drift per parameter",
                 lambda store, args: proficiency_analytics.bias_reports(store),
                 "measurand unit rounds mean_z mean_abs_z mean_en"
                 " slope_z_per_round positive negative biased drifting"),
        cc.table("provider-performance", "own-lab performance per provider",
                 lambda store, args: proficiency_performance.provider_performance(store),
                 performance_columns),
        cc.table("parameter-performance", "own-lab performance per parameter",
                 lambda store, args: proficiency_performance.parameter_performance(store),
                 performance_columns),
    ])
