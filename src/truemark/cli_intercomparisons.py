"""Intercomparison CLI commands.

A round circulates one measurand against a reference value;
participants report once each while the round is open, and the
assessment scores every result with its En number against the
reference, largest disagreement first for review.

Open the round before the artefact circulates, naming the
reference value, its uncertainty and the closing date up front
so no participant can argue the goalposts moved afterwards.
Record each result as it arrives rather than batching them at
the end: a second result from the same participant is refused,
and a result reported after the closing date is refused, so
the register always shows what was known and when. Close the
round only when at least two participants have reported; a
single result proves nothing about agreement. Cancelling keeps
every recorded result on file with the reason, because a
cancelled round is still evidence about the artefact and the
participants who handled it. Read the assessment before the
summary: the verdict list names who disagreed and by how many
combined uncertainties, while the summary only counts them.
A satisfactory verdict means the participant interval overlaps
the reference interval at the stated uncertainties; it does
not mean the raw values matched, and an unsatisfactory verdict
with a tiny stated uncertainty is a claim problem as much as
a measurement problem. Take both readings to the review.
Keep the artefact identity, circulation order and handling
notes with the round paperwork outside this register; the
register deliberately stores values and verdicts only, so a
later dispute starts from numbers nobody could quietly edit.
"""

import argparse

from truemark import cli_common as cc
from truemark import intercomparison_assessment as assessment
from truemark import intercomparison_report as report
from truemark import intercomparisons as rounds

_OPEN_SPEC = (
    "actor code measurand unit title reference_value reference_uncertainty"
    " opened_on closes_on note?"
)
_RESULT_SPEC = "actor intercomparison_id:id participant value uncertainty reported_on note?"
_CLOSE_SPEC = "actor intercomparison_id:id closed_on:on note"
_ID_SPEC = "intercomparison_id:id"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "intercomparison", "measurement intercomparisons")
    leaves = [
        cc.leaf(
            "open",
            "open an intercomparison around a reference value",
            cc.producer(rounds.open_intercomparison, _OPEN_SPEC),
            actor=True,
            flags=(
                "--code",
                "--measurand",
                "--unit",
                "--title",
                "--reference-value",
                "--reference-uncertainty",
                "--opened-on",
                "--closes-on",
            ),
            optional_flags=("--note",),
        ),
        cc.actor_leaf(
            "record-result",
            "record one participant result",
            cc.producer(rounds.record_result, _RESULT_SPEC),
            flags=("--participant", "--value", "--uncertainty", "--reported-on"),
            optional_flags=("--note",),
        ),
        cc.transition(
            "close",
            "close a comparison for assessment",
            cc.producer(rounds.close_intercomparison, _CLOSE_SPEC),
            flags=("--note",),
        ),
        cc.transition(
            "cancel",
            "cancel a comparison with a reason",
            cc.producer(rounds.cancel_intercomparison, _CLOSE_SPEC),
            flags=("--note",),
        ),
        cc.show_leaf(
            "show",
            "show one intercomparison",
            cc.producer(rounds.get_intercomparison, _ID_SPEC),
        ),
        cc.show_leaf(
            "summary",
            "assessment counts for one intercomparison",
            cc.producer(assessment.assessment_summary, _ID_SPEC),
        ),
        cc.leaf(
            "register-summary",
            "round and verdict totals across the register",
            lambda store, args: report.register_summary(store, as_of=cc.as_of_text(args)),
            as_of=True,
        ),
    ]
    tables = [
        cc.table(
            "list",
            "list intercomparisons by closing date",
            lambda store, args: rounds.list_intercomparisons(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            "id code measurand unit reference_value status closes_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "results",
            "participant results for an intercomparison",
            lambda store, args: rounds.list_results(store, args.id),
            "id participant value uncertainty reported_on reported_by",
            id_scoped=True,
        ),
        cc.table(
            "assessment",
            "En-number verdicts, largest disagreement first",
            lambda store, args: assessment.assess_intercomparison(store, args.id),
            "participant value uncertainty difference en_number verdict",
            id_scoped=True,
        ),
        cc.table(
            "participant-history",
            "every round one participant entered, latest first",
            lambda store, args: report.participant_history(store, args.participant),
            "code measurand status closes_on value en_number verdict",
            flags=("--participant",),
        ),
        cc.table(
            "overdue",
            "open rounds past their closing date",
            lambda store, args: report.overdue_rounds(store, as_of=cc.as_of_text(args)),
            "intercomparison_id code measurand closes_on days_overdue participants",
            as_of=True,
        ),
    ]
    cc.register_leaves(group, leaves)
    cc.register_tables(group, tables)
