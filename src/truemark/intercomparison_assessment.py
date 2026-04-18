"""En-number assessment of intercomparison results.

Each participant is scored against the reference value, not
against the other participants: the En number divides the
difference from the reference by the root-sum-square of the
participant uncertainty and the reference uncertainty. A result
with |En| at or under one agrees with the reference inside the
combined stated uncertainty and is satisfactory; beyond one the
intervals do not overlap and the result is unsatisfactory,
however close the raw values look. Assessment reads the stored
results only, so it can be rerun after closing and always
reproduces the same verdicts from the same evidence.
"""

from decimal import Decimal
from typing import NamedTuple

from truemark.intercomparisons import get_intercomparison, list_results
from truemark.store import Store


class ParticipantAssessment(NamedTuple):
    participant: str
    value: Decimal
    uncertainty: Decimal
    difference: Decimal
    en_number: Decimal
    verdict: str


class AssessmentSummary(NamedTuple):
    intercomparison_id: int
    code: str
    status: str
    participants: int
    satisfactory: int
    unsatisfactory: int
    largest_abs_en: Decimal | None
    mean_difference: Decimal | None


def en_number(
    value: Decimal, uncertainty: Decimal, reference: Decimal, reference_uncertainty: Decimal
) -> Decimal:
    """Signed En number for one result against the reference."""
    combined = (uncertainty * uncertainty + reference_uncertainty * reference_uncertainty).sqrt()
    return (value - reference) / combined


def assess_intercomparison(store: Store, intercomparison_id: int) -> list[ParticipantAssessment]:
    """Verdict per participant, largest |En| first for review."""
    comparison = get_intercomparison(store, intercomparison_id)
    assessed = []
    for result in list_results(store, intercomparison_id):
        score = en_number(
            result.value,
            result.uncertainty,
            comparison.reference_value,
            comparison.reference_uncertainty,
        )
        assessed.append(
            ParticipantAssessment(
                participant=result.participant,
                value=result.value,
                uncertainty=result.uncertainty,
                difference=result.value - comparison.reference_value,
                en_number=score,
                verdict="satisfactory" if abs(score) <= 1 else "unsatisfactory",
            )
        )
    return sorted(assessed, key=lambda row: (-abs(row.en_number), row.participant))


def assessment_summary(store: Store, intercomparison_id: int) -> AssessmentSummary:
    """Counts and spread for one comparison, open or closed."""
    comparison = get_intercomparison(store, intercomparison_id)
    assessed = assess_intercomparison(store, intercomparison_id)
    satisfactory = sum(1 for row in assessed if row.verdict == "satisfactory")
    largest = max((abs(row.en_number) for row in assessed), default=None)
    mean_difference = (
        sum((row.difference for row in assessed), Decimal(0)) / len(assessed) if assessed else None
    )
    return AssessmentSummary(
        intercomparison_id=comparison.id,
        code=comparison.code,
        status=comparison.status,
        participants=len(assessed),
        satisfactory=satisfactory,
        unsatisfactory=len(assessed) - satisfactory,
        largest_abs_en=largest,
        mean_difference=mean_difference,
    )
