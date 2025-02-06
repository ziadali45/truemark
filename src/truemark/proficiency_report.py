"""PT round summaries and participant history across rounds."""

from decimal import Decimal
from typing import NamedTuple

from truemark.proficiency import get_round, list_rounds
from truemark.proficiency_results import scored_results
from truemark.store import Store


class RoundSummary(NamedTuple):
    round_code: str
    status: str
    participants: int
    satisfactory: int
    questionable: int
    unsatisfactory: int
    outliers: int
    own_lab_verdict: str
    own_lab_z: Decimal | None
    corrective_actions_open: int


class HistoryEntry(NamedTuple):
    round_code: str
    measurand: str
    unit: str
    value: Decimal
    z_score: Decimal
    en_number: Decimal
    verdict: str
    outlier: bool


def round_summary(store: Store, round_id: int) -> RoundSummary:
    pt_round = get_round(store, round_id)
    scored = scored_results(store, round_id)
    own = [s for s in scored if s.is_own_lab]
    return RoundSummary(
        round_code=pt_round.code,
        status=pt_round.status,
        participants=len(scored),
        satisfactory=sum(1 for s in scored if s.verdict == "satisfactory"),
        questionable=sum(1 for s in scored if s.verdict == "questionable"),
        unsatisfactory=sum(1 for s in scored if s.verdict == "unsatisfactory"),
        outliers=sum(1 for s in scored if s.outlier),
        own_lab_verdict=own[0].verdict if own else "",
        own_lab_z=own[0].z_score if own else None,
        corrective_actions_open=sum(
            1 for s in scored if s.verdict != "satisfactory" and not s.corrective_action
        ),
    )


def _history(store: Store, *, participant_code: str | None) -> list[HistoryEntry]:
    entries: list[HistoryEntry] = []
    for pt_round in list_rounds(store):
        for scored in scored_results(store, pt_round.id):
            match = (
                scored.is_own_lab
                if participant_code is None
                else scored.participant_code == participant_code
            )
            if match:
                entries.append(
                    HistoryEntry(
                        round_code=pt_round.code,
                        measurand=pt_round.measurand,
                        unit=pt_round.unit,
                        value=scored.value,
                        z_score=scored.z_score,
                        en_number=scored.en_number,
                        verdict=scored.verdict,
                        outlier=scored.outlier,
                    )
                )
    return entries


def participant_history(store: Store, participant_code: str) -> list[HistoryEntry]:
    return _history(store, participant_code=participant_code)


def own_lab_history(store: Store) -> list[HistoryEntry]:
    return _history(store, participant_code=None)
