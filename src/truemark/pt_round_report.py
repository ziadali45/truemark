"""Round management report: circulation, windows and scores together.

The scored results say how each laboratory did; this report says
where the round stands — who holds the sample, who is late or
overdue, who withdrew, and which enrolled laboratories never
reported at all. Participants with a result but no enrolment row
(legacy rounds) still appear, marked unenrolled.
"""

from collections import Counter
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark.proficiency import get_round
from truemark.proficiency_results import scored_results
from truemark.pt_participants import list_participants
from truemark.pt_submissions import submission_row
from truemark.store import Store


class ManagementRow(NamedTuple):
    position: int | None
    participant_code: str
    participant_status: str
    submission_state: str
    deadline: date | None
    reported_on: date | None
    days_late: int
    verdict: str
    z_score: Decimal | None
    holds_sample: bool


class ManagementSummary(NamedTuple):
    round_code: str
    round_status: str
    enrolled: int
    withdrawn: int
    reported: int
    on_time: int
    late: int
    late_accepted: int
    overdue: int
    awaiting: int
    sample_with: str
    next_up: str


def management_report(store: Store, round_id: int, *, as_of: date) -> list[ManagementRow]:
    """One row per enrolled participant, plus unenrolled reporters."""
    scored = {row.participant_code: row for row in scored_results(store, round_id)}
    rows: list[ManagementRow] = []
    enrolled_codes: set[str] = set()
    for participant in list_participants(store, round_id):
        enrolled_codes.add(participant.participant_code)
        window = submission_row(store, participant, as_of=as_of)
        score = scored.get(participant.participant_code)
        rows.append(
            ManagementRow(
                position=participant.circulation_position,
                participant_code=participant.participant_code,
                participant_status=participant.status,
                submission_state=window.state,
                deadline=window.deadline,
                reported_on=window.reported_on,
                days_late=window.days_late,
                verdict=score.verdict if score else "",
                z_score=score.z_score if score else None,
                holds_sample=participant.status in ("dispatched", "received"),
            )
        )
    for code in sorted(set(scored) - enrolled_codes):
        score = scored[code]
        rows.append(
            ManagementRow(
                None,
                code,
                "unenrolled",
                "submitted_on_time",
                None,
                None,
                0,
                score.verdict,
                score.z_score,
                False,
            )
        )
    return rows


def management_summary(store: Store, round_id: int, *, as_of: date) -> ManagementSummary:
    pt_round = get_round(store, round_id)
    rows = management_report(store, round_id, as_of=as_of)
    states = Counter(row.submission_state for row in rows)
    holder = next((row.participant_code for row in rows if row.holds_sample), "")
    waiting = [row.participant_code for row in rows if row.participant_status == "enrolled"]
    return ManagementSummary(
        round_code=pt_round.code,
        round_status=pt_round.status,
        enrolled=sum(1 for row in rows if row.participant_status != "unenrolled"),
        withdrawn=states["withdrawn"],
        reported=sum(1 for row in rows if row.reported_on is not None or row.verdict),
        on_time=states["submitted_on_time"],
        late=states["submitted_late"],
        late_accepted=states["submitted_late_accepted"],
        overdue=states["overdue"],
        awaiting=states["awaiting"] + states["due_soon"],
        sample_with=holder,
        next_up=waiting[0] if waiting and not holder else "",
    )


def overdue_participants(store: Store, *, as_of: date) -> list[ManagementRow]:
    """Overdue or unaccepted-late participants across open rounds."""
    rows: list[ManagementRow] = []
    open_rounds = store.query_all("SELECT id FROM pt_rounds WHERE status = 'open' ORDER BY code")
    for entry in open_rounds:
        for row in management_report(store, int(entry["id"]), as_of=as_of):
            if row.submission_state in ("overdue", "submitted_late"):
                rows.append(row)
    return sorted(rows, key=lambda row: (-row.days_late, row.participant_code))
