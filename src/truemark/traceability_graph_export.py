"""Render a traceability graph as DOT, JSON-able dict, or summary.

DOT output is deterministic — nodes in depth/code order, edges
child-to-parent — so an audit pack diff shows exactly which link
changed between two exports. Health drives node colour: green
in calibration, red expired, grey retired, amber not yet
calibrated on the as-of day. Roots are double-circled: their
traceability rests on the external reference in the label.
"""

from datetime import date
from typing import Any, NamedTuple

from truemark.traceability_graph import GraphNode, TraceabilityGraph

_HEALTH_COLOURS = {
    "ok": "darkgreen",
    "expired": "red",
    "retired": "grey50",
    "not_yet_calibrated": "darkorange",
}


class GraphSummary(NamedTuple):
    scope: str
    as_of: date
    standards: int
    roots: int
    leaves: int
    max_depth: int
    expired: int
    retired: int
    not_yet_calibrated: int


def graph_summary(graph: TraceabilityGraph) -> GraphSummary:
    parents = {edge.parent_id for edge in graph.edges}
    return GraphSummary(
        scope=graph.scope,
        as_of=graph.as_of,
        standards=len(graph.nodes),
        roots=len(graph.roots),
        leaves=sum(1 for node in graph.nodes if node.standard_id not in parents),
        max_depth=graph.max_depth,
        expired=sum(1 for node in graph.nodes if node.health == "expired"),
        retired=sum(1 for node in graph.nodes if node.health == "retired"),
        not_yet_calibrated=sum(1 for node in graph.nodes if node.health == "not_yet_calibrated"),
    )


def _dot_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _node_line(node: GraphNode) -> str:
    label = "\\n".join(
        [
            _dot_escape(node.code),
            _dot_escape(node.name),
            f"{node.unit} · expires {node.expires_on.isoformat()}",
            _dot_escape(node.traceability_ref),
        ]
    )
    shape = "doublecircle" if node.parent_id is None else "box"
    colour = _HEALTH_COLOURS[node.health]
    return (
        f'  "std-{node.standard_id}" [label="{label}", shape={shape}, '
        f'color="{colour}", fontcolor="{colour}"];'
    )


def to_dot(graph: TraceabilityGraph) -> str:
    """Graphviz DOT for the lineage, child pointing at its parent."""
    lines = [
        "digraph traceability {",
        f'  label="Traceability lineage: {graph.scope} as of {graph.as_of.isoformat()}";',
        "  labelloc=t;",
        "  rankdir=BT;",
        "  node [style=rounded];",
    ]
    lines.extend(_node_line(node) for node in graph.nodes)
    lines.extend(f'  "std-{edge.child_id}" -> "std-{edge.parent_id}";' for edge in graph.edges)
    lines.append("}")
    return "\n".join(lines) + "\n"


def to_dict(graph: TraceabilityGraph) -> dict[str, Any]:
    """JSON-able graph: nodes, edges, roots and the summary counts."""
    summary = graph_summary(graph)
    return {
        "scope": graph.scope,
        "as_of": graph.as_of.isoformat(),
        "roots": list(graph.roots),
        "max_depth": graph.max_depth,
        "nodes": [
            {
                "standard_id": node.standard_id,
                "code": node.code,
                "name": node.name,
                "unit": node.unit,
                "traceability_ref": node.traceability_ref,
                "calibrated_on": node.calibrated_on.isoformat(),
                "expires_on": node.expires_on.isoformat(),
                "parent_id": node.parent_id,
                "depth": node.depth,
                "health": node.health,
            }
            for node in graph.nodes
        ],
        "edges": [{"child": edge.child_code, "parent": edge.parent_code} for edge in graph.edges],
        "summary": {
            "standards": summary.standards,
            "roots": summary.roots,
            "leaves": summary.leaves,
            "expired": summary.expired,
            "retired": summary.retired,
            "not_yet_calibrated": summary.not_yet_calibrated,
        },
    }
