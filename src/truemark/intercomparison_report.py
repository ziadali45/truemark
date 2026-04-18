"""Register-level intercomparison reporting.

The assessment module scores one round; this module reads across
rounds. Participant history follows one laboratory through every
round it entered, so a single unsatisfactory verdict can be told
apart from a pattern. Overdue rounds are still open after their
closing date, which usually means results are missing rather
than that the artefact is still travelling. The register summary
counts rounds by status and verdicts across the whole register
for the quality review, without naming participants.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.intercomparison_assessment import assess_intercomparison, en_number
from truemark.intercomparisons import list_intercomparisons, list_results
from truemark.store import Store
from truemark.validation import require_text


class ParticipantRound(NamedTuple):
    intercomparison_id: int
    code: str
    measurand: str
    status: str
    closes_on: date
    value: Decimal
    uncertainty: Decimal
    en_number: Decimal
    verdict: str


class OverdueRound(NamedTuple):
    intercomparison_id: int
    code: str
    measurand: str
    closes_on: date
    days_overdue: int
    participants: int


class RegisterSummary(NamedTuple):
    as_of: date
    open_rounds: int
    closed_rounds: int
    cancelled_rounds: int
    overdue_rounds: int
    participants: int
    satisfactory: int
    unsatisfactory: int


def participant_history(store: Store, participant: str) -> list[ParticipantRound]:
    """Every round one participant entered, latest closing first."""
    cleaned = require_text("participant", participant, max_length=100)
    rows = store.query_all(
        "SELECT r.intercomparison_id, i.code, i.measurand, i.status, i.closes_on,"
        " r.value, r.uncertainty, i.reference_value, i.reference_uncertainty"
        " FROM intercomparison_results r"
        " JOIN intercomparisons i ON i.id = r.intercomparison_id"
        " WHERE r.participant = ? ORDER BY i.closes_on DESC, i.code",
        (cleaned,),
    )
    history = []
    for row in rows:
        value = Decimal(str(row[5]))
        uncertainty = Decimal(str(row[6]))
        score = en_number(value, uncertainty, Decimal(str(row[7])), Decimal(str(row[8])))
        history.append(
            ParticipantRound(
                intercomparison_id=int(row[0]),
                code=str(row[1]),
                measurand=str(row[2]),
                status=str(row[3]),
                closes_on=parse_date("closes_on", str(row[4])),
                value=value,
                uncertainty=uncertainty,
                en_number=score,
                verdict="satisfactory" if abs(score) <= 1 else "unsatisfactory",
            )
        )
    return history


def overdue_rounds(store: Store, *, as_of: str) -> list[OverdueRound]:
    """Open rounds past their closing date, longest overdue first."""
    moment = parse_date("as_of", as_of)
    overdue = []
    for comparison in list_intercomparisons(store, status="open"):
        if comparison.closes_on < moment:
            overdue.append(
                OverdueRound(
                    intercomparison_id=comparison.id,
                    code=comparison.code,
                    measurand=comparison.measurand,
                    closes_on=comparison.closes_on,
                    days_overdue=(moment - comparison.closes_on).days,
                    participants=len(list_results(store, comparison.id)),
                )
            )
    return sorted(overdue, key=lambda row: (-row.days_overdue, row.code))


def register_summary(store: Store, *, as_of: str) -> RegisterSummary:
    """Round and verdict totals across the register at a date."""
    moment = parse_date("as_of", as_of)
    comparisons = list_intercomparisons(store)
    satisfactory = unsatisfactory = participants = 0
    for comparison in comparisons:
        for row in assess_intercomparison(store, comparison.id):
            participants += 1
            if row.verdict == "satisfactory":
                satisfactory += 1
            else:
                unsatisfactory += 1
    return RegisterSummary(
        as_of=moment,
        open_rounds=sum(1 for row in comparisons if row.status == "open"),
        closed_rounds=sum(1 for row in comparisons if row.status == "closed"),
        cancelled_rounds=sum(1 for row in comparisons if row.status == "cancelled"),
        overdue_rounds=len(overdue_rounds(store, as_of=as_of)),
        participants=participants,
        satisfactory=satisfactory,
        unsatisfactory=unsatisfactory,
    )


def participant_record_count(store: Store, participant: str) -> int:
    """How many rounds name this participant, for quick checks."""
    cleaned = require_text("participant", participant, max_length=100)
    return records.count_where(
        store,
        "SELECT COUNT(*) FROM intercomparison_results WHERE participant = ?",
        (cleaned,),
    )
