"""Traceability chain graph export: DOT and JSON views of lineage.

The chain commands answer for one standard; auditors and quality
reviews ask for the picture — every standard, what it was
calibrated against, and which links are expired or retired on a
given day. This module builds that graph once and renders it as
Graphviz DOT (for a wall chart or an audit pack) or as a plain
JSON-able dict (for other tooling). Node health is judged on the
``as_of`` day so a historical pack shows the chain as it stood.
"""

from datetime import date
from typing import NamedTuple

from truemark.specs import ReferenceStandard
from truemark.standards import get_standard, list_standards
from truemark.store import Store
from truemark.traceability import chain, descendant_ids


class GraphNode(NamedTuple):
    standard_id: int
    code: str
    name: str
    unit: str
    traceability_ref: str
    calibrated_on: date
    expires_on: date
    parent_id: int | None
    depth: int
    health: str


class GraphEdge(NamedTuple):
    child_id: int
    parent_id: int
    child_code: str
    parent_code: str


class TraceabilityGraph(NamedTuple):
    scope: str
    as_of: date
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    roots: tuple[str, ...]
    max_depth: int


def _health(standard: ReferenceStandard, as_of: date) -> str:
    if not standard.active:
        return "retired"
    if as_of < standard.calibrated_on:
        return "not_yet_calibrated"
    if standard.is_expired_on(as_of):
        return "expired"
    return "ok"


def _depths(standards: dict[int, ReferenceStandard]) -> dict[int, int]:
    """Distance from the chain root for each standard in scope."""
    depths: dict[int, int] = {}
    for standard in standards.values():
        depth = 0
        current = standard
        seen = {current.id}
        while current.parent_standard_id in standards:
            parent_id = current.parent_standard_id
            if parent_id is None or parent_id in seen:
                break
            seen.add(parent_id)
            depth += 1
            current = standards[parent_id]
        depths[standard.id] = depth
    return depths


def build_graph(
    store: Store, *, standard_id: int | None = None, as_of: date | None = None
) -> TraceabilityGraph:
    """The lineage graph for all standards, or one standard's family.

    Scoped to a standard, the graph holds its chain to the root
    plus every descendant calibrated against it — the full set an
    auditor needs to judge that standard's traceability.
    """
    day = as_of or date.today()
    everyone = {standard.id: standard for standard in list_standards(store)}
    if standard_id is None:
        chosen = everyone
        scope = "all"
    else:
        focus = get_standard(store, standard_id)
        keep = {link.standard_id for link in chain(store, standard_id)}
        keep.update(descendant_ids(store, standard_id))
        chosen = {sid: everyone[sid] for sid in keep if sid in everyone}
        scope = focus.code
    depths = _depths(chosen)
    nodes = tuple(
        GraphNode(
            standard_id=s.id,
            code=s.code,
            name=s.name,
            unit=s.unit,
            traceability_ref=s.traceability_ref,
            calibrated_on=s.calibrated_on,
            expires_on=s.expires_on,
            parent_id=s.parent_standard_id,
            depth=depths[s.id],
            health=_health(s, day),
        )
        for s in sorted(chosen.values(), key=lambda item: (depths[item.id], item.code))
    )
    edges = tuple(
        GraphEdge(
            child_id=node.standard_id,
            parent_id=node.parent_id,
            child_code=node.code,
            parent_code=chosen[node.parent_id].code,
        )
        for node in nodes
        if node.parent_id is not None and node.parent_id in chosen
    )
    roots = tuple(node.code for node in nodes if node.parent_id is None)
    return TraceabilityGraph(
        scope=scope,
        as_of=day,
        nodes=nodes,
        edges=edges,
        roots=roots,
        max_depth=max((node.depth for node in nodes), default=0),
    )
