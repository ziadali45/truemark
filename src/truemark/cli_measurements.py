"""Measurement point CLI commands, including per-point decisions."""

import argparse
from typing import Any

from truemark.cli_common import add_group, add_leaf
from truemark.decisions import decide_point, overall_decision
from truemark.measurements import add_point, list_points, record_reading
from truemark.render import render_fields, render_table, to_jsonable
from truemark.specs import MeasurementPoint
from truemark.store import Store


def _point_payload(point: MeasurementPoint) -> dict[str, Any]:
    payload: dict[str, Any] = to_jsonable(point)
    for phase in ("as_found", "as_left"):
        result = decide_point(point, phase=phase)
        payload[f"{phase}_decision"] = result.decision.value if result else None
        payload[f"{phase}_error"] = to_jsonable(result.error) if result else None
    return payload


def _add(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    point = add_point(
        store,
        actor=args.actor,
        job_id=args.job,
        label=args.label,
        nominal=args.nominal,
        unit=args.unit,
        tolerance_plus=args.tolerance_plus,
        tolerance_minus=args.tolerance_minus,
        uncertainty=args.uncertainty,
    )
    return _point_payload(point), render_fields(_point_payload(point))


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    points = list_points(store, args.job)
    payload = {
        "job_id": args.job,
        "overall_decision": overall_decision(points).value,
        "points": [_point_payload(point) for point in points],
    }
    text = render_table(
        payload["points"],
        ["id", "label", "nominal", "unit", "as_found", "as_left", "as_left_decision"],
    )
    return payload, f"{text}\noverall_decision: {payload['overall_decision']}"


def _record(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    point = record_reading(
        store, actor=args.actor, point_id=args.id, phase=args.phase, value=args.value
    )
    return _point_payload(point), render_fields(_point_payload(point))


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    measurements = add_group(subparsers, "measurement", "measurement points")
    parser = add_leaf(measurements, "add", "add a measurement point", _add, actor=True)
    parser.add_argument("--job", type=int, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--nominal", required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--tolerance-plus", required=True)
    parser.add_argument("--tolerance-minus", required=True)
    parser.add_argument("--uncertainty", required=True)
    parser = add_leaf(measurements, "list", "list points with decisions", _list)
    parser.add_argument("--job", type=int, required=True)
    parser = add_leaf(measurements, "record", "record a reading", _record, actor=True)
    parser.add_argument("id", type=int)
    parser.add_argument("--phase", choices=["as_found", "as_left"], required=True)
    parser.add_argument("--value", required=True)
