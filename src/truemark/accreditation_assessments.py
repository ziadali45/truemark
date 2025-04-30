"""Accreditation scope assessments."""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.accreditation import get_scope
from truemark.dates import optional_date, parse_date
from truemark.errors import ConflictError
from truemark.store import Store
from truemark.validation import optional_text, require_choice, require_text

OUTCOMES = ("confirmed", "extended", "reduced", "suspended")
_COLUMNS = "id, scope_id, assessed_on, assessor, outcome, note, next_assessment_on"


class ScopeAssessment(NamedTuple):
    id: int
    scope_id: int
    assessed_on: date
    assessor: str
    outcome: str
    note: str
    next_assessment_on: date | None


def record_assessment(
    store: Store,
    *,
    actor: str,
    scope_id: int,
    assessed_on: str,
    assessor: str,
    outcome: str,
    note: str | None = None,
    next_assessment_on: str | None = None,
) -> ScopeAssessment:
    require_choice("outcome", outcome, OUTCOMES)
    day = parse_date("assessed_on", assessed_on)
    next_day = optional_date("next_assessment_on", next_assessment_on)
    if next_day is not None and next_day <= day:
        raise ConflictError("next_assessment_on must be after assessed_on")
    with store.mutation(actor) as actor:
        scope = get_scope(store, scope_id)
        assessment_id = records.insert_fields(
            store,
            "scope_assessments",
            {
                "scope_id": scope_id,
                "assessed_on": day.isoformat(),
                "assessor": require_text("assessor", assessor, max_length=100),
                "outcome": outcome,
                "note": optional_text("note", note),
                "next_assessment_on": next_day.isoformat() if next_day else None,
            },
        )
        if outcome == "suspended" and scope.status == "active":
            records.update_fields(store, "accreditation_scopes", scope_id, {"status": "suspended"})
        records.audit_change(
            store, actor, f"scope.assessment.{outcome}", "scope", scope_id, scope.code
        )
    return records.get_record(
        store, ScopeAssessment, "scope_assessments", _COLUMNS, assessment_id, "assessment"
    )


def list_assessments(store: Store, scope_id: int) -> list[ScopeAssessment]:
    get_scope(store, scope_id)
    return records.list_records(
        store,
        ScopeAssessment,
        f"SELECT {_COLUMNS} FROM scope_assessments WHERE scope_id = ? ORDER BY assessed_on, id",
        (scope_id,),
    )
