"""Procedure revisions: draft, approve, supersede, in-force lookup."""

import pytest

from helpers import ACTOR
from truemark.errors import BlockedError, InvalidTransitionError
from truemark.procedure_revisions import (
    approve_revision,
    current_revision,
    draft_revision,
    list_revisions,
    revision_in_force,
)
from truemark.procedures import create_procedure
from truemark.store import Store


def _procedure(store: Store) -> int:
    procedure = create_procedure(
        store,
        actor=ACTOR,
        code="PROC-REV",
        name="Caliper method",
        instrument_type="caliper",
        required_competency=3,
    )
    return procedure.id


def test_revision_lifecycle_and_supersede(store: Store) -> None:
    procedure_id = _procedure(store)
    first = draft_revision(store, actor=ACTOR, procedure_id=procedure_id, summary="Initial issue")
    assert first.revision_no == 1
    assert first.status == "draft"
    assert current_revision(store, procedure_id) is None
    approved = approve_revision(store, actor=ACTOR, revision_id=first.id, effective_on="2026-01-01")
    assert approved.status == "effective"
    assert approved.approved_by == ACTOR
    second = draft_revision(
        store, actor=ACTOR, procedure_id=procedure_id, summary="Tightened tolerance"
    )
    assert second.revision_no == 2
    with pytest.raises(BlockedError, match="must be after"):
        approve_revision(store, actor=ACTOR, revision_id=second.id, effective_on="2025-12-01")
    approve_revision(store, actor=ACTOR, revision_id=second.id, effective_on="2026-06-01")
    revisions = list_revisions(store, procedure_id)
    assert [rev.status for rev in revisions] == ["superseded", "effective"]
    current = current_revision(store, procedure_id)
    assert current is not None and current.revision_no == 2
    in_force = revision_in_force(store, procedure_id, on="2026-03-15")
    assert in_force is not None and in_force.revision_no == 1
    assert revision_in_force(store, procedure_id, on="2025-01-01") is None
    with pytest.raises(InvalidTransitionError):
        approve_revision(store, actor=ACTOR, revision_id=second.id, effective_on="2026-07-01")
