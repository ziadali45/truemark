"""Traceability graph: scope, health, DOT and JSON export."""

from datetime import date
from pathlib import Path

import pytest

from helpers import ACTOR, cli_json, make_standard, run_cli
from truemark.standards import retire_standard, set_parent_standard
from truemark.store import Store
from truemark.traceability_graph import build_graph
from truemark.traceability_graph_export import graph_summary, to_dict, to_dot

AS_OF = date(2026, 12, 25)


def _family(store: Store) -> tuple[int, int, int]:
    root = make_standard(store, code="ROOT", expires="2027-06-30")
    mid = make_standard(store, code="MID", expires="2027-06-30")
    leaf = make_standard(store, code="LEAF", expires="2026-12-01")
    set_parent_standard(store, actor=ACTOR, standard_id=mid.id, parent_id=root.id)
    set_parent_standard(store, actor=ACTOR, standard_id=leaf.id, parent_id=mid.id)
    return root.id, mid.id, leaf.id


def test_full_graph_nodes_edges_and_health(store: Store) -> None:
    _family(store)
    other = make_standard(store, code="OTHER", expires="2027-06-30")
    retire_standard(store, actor=ACTOR, standard_id=other.id)
    graph = build_graph(store, as_of=AS_OF)
    assert graph.scope == "all"
    assert [node.code for node in graph.nodes] == ["OTHER", "ROOT", "MID", "LEAF"]
    assert graph.roots == ("OTHER", "ROOT")
    assert graph.max_depth == 2
    health = {node.code: node.health for node in graph.nodes}
    assert health == {"OTHER": "retired", "ROOT": "ok", "MID": "ok", "LEAF": "expired"}
    assert [(edge.child_code, edge.parent_code) for edge in graph.edges] == [
        ("MID", "ROOT"),
        ("LEAF", "MID"),
    ]
    summary = graph_summary(graph)
    assert (summary.standards, summary.roots, summary.leaves) == (4, 2, 2)
    assert (summary.expired, summary.retired, summary.not_yet_calibrated) == (1, 1, 0)


def test_scoped_graph_is_chain_plus_descendants(store: Store) -> None:
    _root_id, mid_id, _leaf_id = _family(store)
    make_standard(store, code="UNRELATED", expires="2027-06-30")
    graph = build_graph(store, standard_id=mid_id, as_of=AS_OF)
    assert graph.scope == "MID"
    assert [node.code for node in graph.nodes] == ["ROOT", "MID", "LEAF"]
    assert graph.roots == ("ROOT",)


def test_health_before_calibration(store: Store) -> None:
    _family(store)
    graph = build_graph(store, as_of=date(2026, 1, 1))
    assert {node.health for node in graph.nodes} == {"not_yet_calibrated"}


def test_dot_export_is_deterministic_and_coloured(store: Store) -> None:
    root_id, mid_id, leaf_id = _family(store)
    graph = build_graph(store, as_of=AS_OF)
    dot = to_dot(graph)
    assert dot == to_dot(build_graph(store, as_of=AS_OF))
    lines = dot.splitlines()
    assert lines[0] == "digraph traceability {"
    assert lines[1] == '  label="Traceability lineage: all as of 2026-12-25";'
    assert f'  "std-{leaf_id}" -> "std-{mid_id}";' in lines
    assert f'  "std-{mid_id}" -> "std-{root_id}";' in lines
    root_line = next(line for line in lines if line.startswith(f'  "std-{root_id}" ['))
    assert "shape=doublecircle" in root_line
    assert 'color="darkgreen"' in root_line
    leaf_line = next(line for line in lines if line.startswith(f'  "std-{leaf_id}" ['))
    assert "shape=box" in leaf_line
    assert 'color="red"' in leaf_line
    assert lines[-1] == "}"


def test_json_export_shape(store: Store) -> None:
    _family(store)
    payload = to_dict(build_graph(store, as_of=AS_OF))
    assert payload["scope"] == "all"
    assert payload["as_of"] == "2026-12-25"
    assert payload["roots"] == ["ROOT"]
    assert payload["max_depth"] == 2
    assert payload["edges"] == [
        {"child": "MID", "parent": "ROOT"},
        {"child": "LEAF", "parent": "MID"},
    ]
    leaf = payload["nodes"][-1]
    assert leaf["code"] == "LEAF"
    assert leaf["depth"] == 2
    assert leaf["health"] == "expired"
    assert leaf["expires_on"] == "2026-12-01"
    assert payload["summary"] == {
        "standards": 3,
        "roots": 1,
        "leaves": 1,
        "expired": 1,
        "retired": 0,
        "not_yet_calibrated": 0,
    }


def test_graph_cli_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    summary = cli_json(lab_db, capsys, "standard", "graph-summary", "--as-of", "2026-12-25")
    assert summary["standards"] == 1
    assert summary["roots"] == 1
    payload = cli_json(lab_db, capsys, "standard", "graph-json", "--as-of", "2026-12-25")
    assert payload["nodes"][0]["code"] == "STD-1"
    assert payload["edges"] == []
    assert run_cli(lab_db, "standard", "graph-dot", "--as-of", "2026-12-25") == 0
    out = capsys.readouterr().out
    assert out.startswith("digraph traceability {")
    assert "STD-1" in out
    scoped = cli_json(
        lab_db, capsys, "standard", "graph-summary", "--standard", "1", "--as-of", "2026-12-25"
    )
    assert scoped["scope"] == "STD-1"
