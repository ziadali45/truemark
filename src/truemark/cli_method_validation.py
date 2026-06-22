"""Method validation CLI commands.

The group walks a validation from plan to decision: create the
plan, state acceptance criteria, record results against them,
read the computed verdict, then approve or reject with a
conclusion. Approval is gated in the domain on every criterion
passing, so the CLI cannot talk its way around the evidence.
"""

import argparse

from truemark import cli_common as cc
from truemark import method_validation as mv
from truemark import uncertainty_studies as us


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "method-validation", "laboratory method validations")
    parsers = cc.register_leaves(
        group,
        [
            cc.leaf(
                "create",
                "create a method validation plan",
                cc.producer(
                    mv.create_validation,
                    "actor code title method_ref planned_on:on procedure_id:procedure owner due_on",
                ),
                actor=True,
                on=True,
                flags=("--code", "--title", "--method-ref"),
                ids=("--procedure",),
            ),
            cc.transition(
                "add-criterion",
                "add an acceptance criterion",
                cc.producer(
                    mv.add_criterion,
                    "actor validation_id:id parameter criterion_kind:kind limit_value:limit unit",
                ),
                on=False,
                flags=("--parameter", "--kind", "--limit"),
            ),
            cc.transition(
                "record-result",
                "record a result against a criterion",
                cc.producer(
                    mv.record_result,
                    "actor criterion_id:id observed_value:value measured_on:on note",
                ),
                flags=("--value",),
                note=True,
            ),
            cc.leaf(
                "verdict",
                "computed validation verdict",
                cc.producer(mv.validation_verdict, "validation_id:id"),
                id_scoped=True,
            ),
            cc.transition(
                "approve",
                "approve a passing validation",
                cc.producer(mv.approve_validation, "actor validation_id:id on conclusion"),
                flags=("--conclusion",),
            ),
            cc.transition(
                "reject",
                "reject a validation",
                cc.producer(mv.reject_validation, "actor validation_id:id on conclusion"),
                flags=("--conclusion",),
            ),
            cc.leaf(
                "summary",
                "validation register summary",
                cc.producer(mv.validation_summary, "as_of!"),
                as_of=True,
            ),
        ],
    )
    parsers["create"].add_argument("--owner")
    parsers["create"].add_argument("--due-on")
    parsers["add-criterion"].add_argument("--unit")
    cc.add_show_leaf(group, "show one method validation", mv.get_validation)
    cc.register_tables(
        group,
        [
            cc.table(
                "list",
                "list method validations",
                lambda store, args: mv.list_validations(
                    store, status=args.status, **cc.page_kwargs(args)
                ),
                "id code title method_ref status owner planned_on due_on",
                status=True,
                paged=True,
            ),
            cc.table(
                "criteria",
                "acceptance criteria for a validation",
                cc.producer(mv.list_criteria, "validation_id:id"),
                "id parameter criterion_kind limit_value unit",
                id_scoped=True,
            ),
            cc.table(
                "results",
                "results recorded for a validation",
                cc.producer(mv.list_results, "validation_id:id"),
                "id criterion_id observed_value measured_on recorded_by note",
                id_scoped=True,
            ),
            cc.table(
                "verdicts",
                "per-criterion verdicts for a validation",
                cc.producer(mv.criterion_verdicts, "validation_id:id"),
                "criterion_id parameter criterion_kind limit_value unit"
                " observed_value results verdict",
                id_scoped=True,
            ),
        ],
    )
    _register_studies(group)


def _register_studies(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Uncertainty-study leaves beside the validation register."""
    study_spec = (
        "actor code title measurand unit method_ref target_uncertainty:target"
        " max_bias max_rsd_pct:max_rsd planned_on:on"
        " min_observations:min_observations# procedure_id:procedure due_on"
    )
    parsers = cc.leaves(
        group,
        cc.leaf(
            "study-create",
            "open an uncertainty validation study",
            cc.producer(us.create_study, study_spec),
            actor=True,
            on=True,
            ids=("--procedure",),
            flags=(
                "--code",
                "--title",
                "--measurand",
                "--unit",
                "--method-ref",
                "--target",
                "--max-bias",
                "--max-rsd",
                "--min-observations",
            ),
        ),
        cc.transition(
            "study-observe",
            "record one study observation",
            cc.producer(
                us.add_observation,
                "actor study_id:id label observed_uncertainty:estimate bias recorded_on:on note",
            ),
            flags=("--label", "--estimate", "--bias"),
            note=True,
        ),
        cc.transition(
            "study-submit",
            "submit a collecting study for review",
            cc.producer(us.submit_study, "actor study_id:id submitted_on:on"),
        ),
        cc.transition(
            "study-signoff",
            "approve or reject a study in review",
            cc.producer(us.sign_off_study, "actor study_id:id outcome signed_on:on conclusion"),
            flags=("--outcome", "--conclusion"),
        ),
        cc.leaf(
            "study-assessment",
            "computed study verdict and statistics",
            cc.producer(us.assess_study, "study_id:id"),
            id_scoped=True,
        ),
    )
    parsers["study-create"].add_argument("--due-on")
    cc.tables(
        group,
        cc.table(
            "studies",
            "list uncertainty studies",
            lambda store, args: us.list_studies(store, status=args.status, **cc.page_kwargs(args)),
            "id code title measurand unit target_uncertainty status owner planned_on due_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "study-observations",
            "observations recorded for a study",
            cc.producer(us.list_observations, "study_id:id"),
            "id label observed_uncertainty bias recorded_by recorded_on",
            id_scoped=True,
        ),
        cc.table(
            "study-summary",
            "study register load by status",
            cc.producer(us.study_summary, "as_of@"),
            "status studies overdue oldest_due_on",
            as_of=True,
        ),
    )
