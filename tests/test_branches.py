"""Branch registry: creation, listing, activation guard."""

import pytest

from helpers import ACTOR
from truemark.branches import (
    create_branch,
    get_branch,
    get_branch_by_code,
    list_branches,
    require_active_branch,
    set_branch_active,
)
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.specs import CalibrationJob
from truemark.store import Store


def test_create_and_fetch_branch(store: Store) -> None:
    branch = create_branch(
        store,
        actor=ACTOR,
        code="CAI-1",
        name="Cairo main lab",
        city="Cairo",
        timezone="Africa/Cairo",
        opened_on="2024-03-01",
    )
    assert branch.id == 1
    assert branch.active is True
    assert branch.opened_on is not None and branch.opened_on.isoformat() == "2024-03-01"
    assert get_branch(store, 1) == branch
    assert get_branch_by_code(store, "CAI-1") == branch


def test_branch_code_must_be_unique_and_well_formed(store: Store) -> None:
    create_branch(store, actor=ACTOR, code="ALX", name="Alexandria")
    with pytest.raises(ConflictError):
        create_branch(store, actor=ACTOR, code="ALX", name="Duplicate")
    with pytest.raises(ValidationError):
        create_branch(store, actor=ACTOR, code="bad code!", name="Bad")
    with pytest.raises(ValidationError):
        create_branch(store, actor=ACTOR, code="GIZ", name="  ")
    with pytest.raises(ValidationError):
        create_branch(store, actor=ACTOR, code="GIZ", name="Giza", opened_on="01/03/2024")


def test_list_branches_active_filter_and_pagination(store: Store) -> None:
    create_branch(store, actor=ACTOR, code="B2", name="Second")
    create_branch(store, actor=ACTOR, code="B1", name="First")
    third = create_branch(store, actor=ACTOR, code="B3", name="Third")
    set_branch_active(store, actor=ACTOR, branch_id=third.id, active=False)
    assert [b.code for b in list_branches(store)] == ["B1", "B2", "B3"]
    assert [b.code for b in list_branches(store, active_only=True)] == ["B1", "B2"]
    assert [b.code for b in list_branches(store, limit=1, offset=1)] == ["B2"]


def test_deactivate_branch_with_open_jobs_is_blocked(store: Store, job: CalibrationJob) -> None:
    branch = create_branch(store, actor=ACTOR, code="CAI-1", name="Cairo")
    store.execute("UPDATE calibration_jobs SET branch_id = ? WHERE id = ?", (branch.id, job.id))
    with pytest.raises(BlockedError, match="open job"):
        set_branch_active(store, actor=ACTOR, branch_id=branch.id, active=False)
    store.execute("UPDATE calibration_jobs SET status = 'completed' WHERE id = ?", (job.id,))
    closed = set_branch_active(store, actor=ACTOR, branch_id=branch.id, active=False)
    assert closed.active is False
    with pytest.raises(BlockedError, match="inactive"):
        require_active_branch(store, branch.id)
    with pytest.raises(ConflictError):
        set_branch_active(store, actor=ACTOR, branch_id=branch.id, active=False)


def test_missing_branch_raises_not_found(store: Store) -> None:
    with pytest.raises(NotFoundError):
        get_branch(store, 99)
    with pytest.raises(NotFoundError):
        get_branch_by_code(store, "NOPE")
