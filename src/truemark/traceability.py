"""Traceability chains: standard-to-standard calibration lineage.

A standard calibrated in-house points at the standard it was calibrated
against; a standard with no parent is a root whose traceability rests
on its external reference. The chain from a working standard to its
root must be intact — every link active and in calibration — for work
supported by that standard to be certifiable.
"""

from datetime import date
from itertools import pairwise
from typing import NamedTuple

from truemark.errors import BlockedError, ExpiredStandardError
from truemark.specs import ReferenceStandard
from truemark.standards import get_standard
from truemark.store import Store

MAX_CHAIN_DEPTH = 32


class ChainLink(NamedTuple):
    standard_id: int
    code: str
    traceability_ref: str
    calibrated_on: date
    expires_on: date
    active: bool
    is_root: bool
    depth: int


def _walk(store: Store, standard_id: int) -> list[ReferenceStandard]:
    chain: list[ReferenceStandard] = []
    seen: set[int] = set()
    current: ReferenceStandard | None = get_standard(store, standard_id)
    while current is not None:
        if current.id in seen:
            raise BlockedError(f"traceability chain for standard {standard_id} contains a cycle")
        if len(chain) >= MAX_CHAIN_DEPTH:
            raise BlockedError(
                f"traceability chain for standard {standard_id} exceeds {MAX_CHAIN_DEPTH} links"
            )
        seen.add(current.id)
        chain.append(current)
        current = (
            get_standard(store, current.parent_standard_id)
            if current.parent_standard_id is not None
            else None
        )
    return chain


def chain(store: Store, standard_id: int) -> list[ChainLink]:
    """Links from the standard itself up to the root, in order."""
    standards = _walk(store, standard_id)
    return [
        ChainLink(
            standard_id=standard.id,
            code=standard.code,
            traceability_ref=standard.traceability_ref,
            calibrated_on=standard.calibrated_on,
            expires_on=standard.expires_on,
            active=standard.active,
            is_root=standard.parent_standard_id is None,
            depth=depth,
        )
        for depth, standard in enumerate(standards)
    ]


def validate_chain(store: Store, standard_id: int, *, on: date) -> list[ChainLink]:
    """Refuse when any link is retired or out of calibration on ``on``.

    Each ancestor must also have been in calibration when its child
    was calibrated; linking enforces that at write time, and this
    re-checks it so a chain edited around the domain rules still
    cannot certify work.
    """
    standards = _walk(store, standard_id)
    for standard in standards:
        if not standard.active:
            raise ExpiredStandardError(
                f"traceability chain broken: standard {standard.code} is retired"
            )
        if standard.is_expired_on(on):
            raise ExpiredStandardError(
                f"traceability chain broken: standard {standard.code} "
                f"expired on {standard.expires_on}, cannot support work on {on}"
            )
        if on < standard.calibrated_on:
            raise ExpiredStandardError(
                f"traceability chain broken: standard {standard.code} "
                f"was not calibrated until {standard.calibrated_on}"
            )
    for child, parent in pairwise(standards):
        if not parent.calibrated_on <= child.calibrated_on <= parent.expires_on:
            raise BlockedError(
                f"traceability chain broken: {parent.code} was not in calibration "
                f"when {child.code} was calibrated on {child.calibrated_on}"
            )
        if parent.unit != child.unit:
            raise BlockedError(
                f"traceability chain broken: unit mismatch {child.code} "
                f"{child.unit!r} vs {parent.code} {parent.unit!r}"
            )
    return chain(store, standard_id)


def descendant_ids(store: Store, standard_id: int) -> list[int]:
    """The standard plus every standard calibrated against it, recursively."""
    get_standard(store, standard_id)
    rows = store.query_all(
        """
        WITH RECURSIVE descendants(id) AS (
            SELECT ?
            UNION
            SELECT s.id FROM reference_standards s
            JOIN descendants d ON s.parent_standard_id = d.id
        )
        SELECT id FROM descendants ORDER BY id
        """,
        (standard_id,),
    )
    return [int(row["id"]) for row in rows]
