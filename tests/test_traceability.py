"""Traceability chain walking, validation and descendants."""

from datetime import date

import pytest

from helpers import ACTOR, make_job, make_point, make_standard
from truemark.certificates import check_issuable, issue_certificate
from truemark.errors import BlockedError, ExpiredStandardError, NotFoundError
from truemark.jobs_lifecycle import transition_job
from truemark.measurements import record_reading
from truemark.specs import JobStatus
from truemark.standards import retire_standard, set_parent_standard
from truemark.store import Store
from truemark.traceability import chain, descendant_ids, validate_chain


def linked_chain(store: Store) -> tuple[int, int, int]:
    root = make_standard(store, code="STD-ROOT")
    middle = make_standard(store, code="STD-MID")
    leaf = make_standard(store, code="STD-LEAF")
    set_parent_standard(store, actor=ACTOR, standard_id=middle.id, parent_id=root.id)
    set_parent_standard(store, actor=ACTOR, standard_id=leaf.id, parent_id=middle.id)
    return root.id, middle.id, leaf.id


def test_chain_walks_to_root(store: Store) -> None:
    root_id, middle_id, leaf_id = linked_chain(store)
    links = chain(store, leaf_id)
    assert [link.code for link in links] == ["STD-LEAF", "STD-MID", "STD-ROOT"]
    assert [link.depth for link in links] == [0, 1, 2]
    assert links[-1].is_root
    assert not links[0].is_root
    assert descendant_ids(store, root_id) == sorted([root_id, middle_id, leaf_id])
    assert descendant_ids(store, leaf_id) == [leaf_id]
    with pytest.raises(NotFoundError):
        chain(store, 999)


def test_validate_chain_accepts_intact_chain(store: Store) -> None:
    _root, _middle, leaf_id = linked_chain(store)
    links = validate_chain(store, leaf_id, on=date(2026, 12, 11))
    assert len(links) == 3


def test_validate_chain_refuses_expired_ancestor(store: Store) -> None:
    root = make_standard(store, code="STD-ROOT", expires="2026-12-31")
    leaf = make_standard(store, code="STD-LEAF", expires="2027-12-31")
    set_parent_standard(store, actor=ACTOR, standard_id=leaf.id, parent_id=root.id)
    with pytest.raises(ExpiredStandardError, match="STD-ROOT expired"):
        validate_chain(store, leaf.id, on=date(2027, 2, 1))
    # Before the root expired the same chain was sound.
    assert len(validate_chain(store, leaf.id, on=date(2026, 12, 11))) == 2


def test_validate_chain_refuses_retired_ancestor(store: Store) -> None:
    root_id, _middle, leaf_id = linked_chain(store)
    retire_standard(store, actor=ACTOR, standard_id=root_id)
    with pytest.raises(ExpiredStandardError, match="retired"):
        validate_chain(store, leaf_id, on=date(2026, 12, 11))


def test_validate_chain_detects_cycle_written_around_domain(store: Store) -> None:
    root_id, _middle, leaf_id = linked_chain(store)
    # Simulate a hand-edited database: the domain refuses cycles, so
    # validation must still catch one rather than loop forever.
    store.execute(
        "UPDATE reference_standards SET parent_standard_id = ? WHERE id = ?",
        (leaf_id, root_id),
    )
    with pytest.raises(BlockedError, match="cycle"):
        validate_chain(store, leaf_id, on=date(2026, 12, 11))


def test_broken_chain_blocks_certificate(store: Store) -> None:
    root = make_standard(store, code="STD-ROOT", expires="2026-12-15")
    child = make_standard(store, code="STD-CHILD", expires="2027-12-31")
    set_parent_standard(store, actor=ACTOR, standard_id=child.id, parent_id=root.id)
    job = make_job(store, standard=child)
    point = make_point(store, job.id)
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_found", value="10.9")
    record_reading(store, actor=ACTOR, point_id=point.id, phase="as_left", value="10.1")
    for target in (JobStatus.SCHEDULED, JobStatus.IN_PROGRESS, JobStatus.AWAITING_REVIEW):
        transition_job(store, actor=ACTOR, job_id=job.id, target=target)
    transition_job(
        store, actor=ACTOR, job_id=job.id, target=JobStatus.COMPLETED, on=date(2026, 12, 10)
    )
    # Issuable while the root was still in calibration...
    assert check_issuable(store, job.id, issued_on=date(2026, 12, 11)).value == "pass"
    # ...but not after the root expired, even though the child is valid.
    with pytest.raises(ExpiredStandardError, match="STD-ROOT expired"):
        issue_certificate(
            store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-20"
        )
