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
    pt_circulation,
    pt_participants,
    pt_round_report,
    pt_submissions,
)
from truemark.nonconformances import parse_severity


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "pt", "proficiency testing rounds")
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "create",
                "create a PT round",
                cc.producer(
                    proficiency.create_round,
                    "actor code title measurand unit assigned_value"
                    " assigned_uncertainty sigma_pt provider? branch_id:branch",
                ),
                actor=True,
                optional_flags=("--provider",),
                flags=(
                    "--code",
                    "--title",
                    "--measurand",
                    "--unit",
                    "--assigned-value",
                    "--assigned-uncertainty",
                    "--sigma-pt",
                ),
            )
        ],
    )
    cc.add_id_arg(parsers["create"], "--branch")
    cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list PT rounds",
                lambda store, args: proficiency.list_rounds(
                    store, status=args.status, **cc.page_kwargs(args)
                ),
                "id code title measurand unit status assigned_value sigma_pt",
                status=True,
                paged=True,
            )
        ],
    )
    cc.add_show_leaf(group, "show one PT round", proficiency.get_round)
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "open",
                "open a PT round",
                cc.producer(proficiency.open_round, "actor round_id:id opened_on:on"),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "close",
                "close a PT round",
                cc.producer(proficiency.close_round, "actor round_id:id closed_on:on"),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "summary",
                "PT round summary",
                cc.producer(proficiency_report.round_summary, "round_id:id"),
            ),
            cc.leaf(
                "corrective",
                "set corrective action",
                cc.producer(proficiency_results.set_corrective_action, "actor result_id:id action"),
                actor=True,
                flags=("--action",),
            ),
            cc.leaf(
                "raise-nc",
                "raise NC from a PT result",
                lambda store, args: proficiency_results.raise_nonconformance(
                    store,
                    actor=args.actor,
                    result_id=args.id,
                    job_id=args.job,
                    code=args.code,
                    opened_on=args.on,
                    severity=parse_severity(args.severity or "major"),
                ),
                actor=True,
                on=True,
                required_ids=("--job",),
                flags=("--code",),
                optional_flags=("--severity",),
            ),
        ],
        id_scoped=True,
    )
    _register_results(group)
    _register_management(group)


def _register_results(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "record",
                "record a participant result",
                cc.producer(
                    proficiency_results.record_result,
                    "actor round_id:round participant_code:participant value"
                    " uncertainty reported_on participant_name:name?"
                    " is_own_lab:own_lab",
                ),
                actor=True,
                required_ids=("--round",),
                optional_flags=("--name",),
                flags=("--participant", "--value", "--uncertainty", "--reported-on"),
            )
        ],
    )
    parsers["record"].add_argument("--own-lab", action="store_true")
    history = "round_code measurand unit value z_score en_number verdict outlier"
    performance = (
        "group measurand unit rounds satisfactory questionable"
        " unsatisfactory satisfactory_pct mean_z mean_abs_en worst_abs_z"
    )
    cc.register_tables(
        group,
        [
            cc.table(
                "scored",
                "scored results for a round",
                cc.producer(proficiency_results.scored_results, "round_id:id"),
                "participant_code value uncertainty z_score en_number verdict"
                " en_satisfactory outlier",
                id_scoped=True,
            ),
            cc.table(
                "history",
                "participant history across rounds",
                cc.producer(proficiency_report.participant_history, "participant_code:participant"),
                history,
                flags=("--participant",),
            ),
            cc.table(
                "own-history",
                "own lab PT history",
                cc.producer(proficiency_report.own_lab_history, ""),
                history,
            ),
            cc.table(
                "trend",
                "own-lab z/En trend per parameter",
                cc.producer(proficiency_analytics.parameter_trend, "measurand"),
                "measurand unit round_code provider z_score en_number verdict"
                " delta_z rolling_mean_z",
                optional_flags=("--measurand",),
            ),
            cc.table(
                "bias",
                "own-lab bias and drift per parameter",
                cc.producer(proficiency_analytics.bias_reports, ""),
                "measurand unit rounds mean_z mean_abs_z mean_en"
                " slope_z_per_round positive negative biased drifting",
            ),
            cc.table(
                "provider-performance",
                "own-lab performance per provider",
                cc.producer(proficiency_performance.provider_performance, ""),
                performance,
            ),
            cc.table(
                "parameter-performance",
                "own-lab performance per parameter",
                cc.producer(proficiency_performance.parameter_performance, ""),
                performance,
            ),
        ],
    )


def _register_management(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "enroll",
                "enrol a participant in a round",
                cc.producer(
                    pt_participants.enroll_participant,
                    "actor round_id:id participant_code:participant participant_name:name?"
                    " is_own_lab:own_lab circulation_position:position"
                    " submission_deadline:deadline",
                ),
                actor=True,
                flags=("--participant",),
                optional_flags=("--name", "--deadline"),
            ),
            cc.leaf(
                "dispatch",
                "dispatch the sample to a participant",
                cc.producer(
                    pt_circulation.dispatch_sample, "actor participant_id:id dispatched_on:on"
                ),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "receive",
                "record sample receipt by a participant",
                cc.producer(
                    pt_circulation.receive_sample, "actor participant_id:id received_on:on"
                ),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "return",
                "record sample return from a participant",
                cc.producer(pt_circulation.return_sample, "actor participant_id:id returned_on:on"),
                actor=True,
                on=True,
            ),
            cc.leaf(
                "withdraw",
                "withdraw a participant from a round",
                cc.producer(pt_circulation.withdraw_participant, "actor participant_id:id reason"),
                actor=True,
                flags=("--reason",),
            ),
            cc.leaf(
                "deadline",
                "set or extend a submission deadline",
                cc.producer(pt_submissions.set_deadline, "actor participant_id:id deadline"),
                actor=True,
                flags=("--deadline",),
            ),
            cc.leaf(
                "accept-late",
                "accept a late participant result",
                cc.producer(
                    pt_submissions.accept_late, "actor participant_id:id accepted_on:on reason"
                ),
                actor=True,
                on=True,
                flags=("--reason",),
            ),
            cc.leaf(
                "management-summary",
                "round management totals",
                cc.producer(pt_round_report.management_summary, "round_id:id as_of!"),
                as_of=True,
            ),
        ],
        id_scoped=True,
    )
    parsers["enroll"].add_argument("--position", type=int)
    parsers["enroll"].add_argument("--own-lab", action="store_true")
    cc.register_tables(
        group,
        [
            cc.table(
                "participants",
                "participants in circulation order",
                cc.producer(pt_participants.list_participants, "round_id:id status"),
                "id participant_code circulation_position status submission_deadline",
                status=True,
                id_scoped=True,
            ),
            cc.table(
                "submissions",
                "submission window state per participant",
                cc.producer(pt_submissions.submission_board, "round_id:id as_of!"),
                "participant_code position participant_status deadline reported_on"
                " state days_late days_remaining",
                as_of=True,
                id_scoped=True,
            ),
            cc.table(
                "management",
                "round management report",
                cc.producer(pt_round_report.management_report, "round_id:id as_of!"),
                "position participant_code participant_status submission_state"
                " deadline reported_on days_late verdict z_score holds_sample",
                as_of=True,
                id_scoped=True,
            ),
            cc.table(
                "overdue",
                "overdue participants across open rounds",
                cc.producer(pt_round_report.overdue_participants, "as_of!"),
                "participant_code submission_state deadline days_late verdict",
                as_of=True,
            ),
        ],
    )
