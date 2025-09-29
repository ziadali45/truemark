"""Measurement point CLI commands, including per-point decisions."""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark.decisions import DecisionRule, decide_point, overall_decision
from truemark.jobs import get_job
from truemark.measurements import add_point, list_points, record_reading
from truemark.render import render_table, to_jsonable
from truemark.specs import MeasurementPoint
from truemark.store import Store


def _point_payload(point: MeasurementPoint, rule: DecisionRule) -> dict[str, Any]:
    payload: dict[str, Any] = to_jsonable(point)
    for phase in ("as_found", "as_left"):
        result = decide_point(point, phase=phase, rule=rule)
        payload[f"{phase}_decision"] = result.decision.value if result else None
        payload[f"{phase}_error"] = to_jsonable(result.error) if result else None
    return payload


def _job_rule(store: Store, job_id: int) -> DecisionRule:
    return DecisionRule(get_job(store, job_id).decision_rule)


def _add(store: Store, args: argparse.Namespace) -> dict[str, Any]:
    point = add_point(
        store,
        actor=args.actor,
        job_id=args.job,
        parameter=args.parameter or "",
        **cc.point_kwargs(args),
    )
    return _point_payload(point, _job_rule(store, args.job))


def _list(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    rule = _job_rule(store, args.job)
    points = list_points(store, args.job)
    payload = {
        "job_id": args.job,
        "decision_rule": rule.value,
        "overall_decision": overall_decision(points, rule=rule).value,
        "points": [_point_payload(point, rule) for point in points],
    }
    text = render_table(
        payload["points"],
        ["id", "label", "nominal", "unit", "as_found", "as_left", "as_left_decision"],
    )
    return payload, f"{text}\noverall_decision: {payload['overall_decision']} ({rule.value})"


def _record(store: Store, args: argparse.Namespace) -> dict[str, Any]:
    point = record_reading(
        store, actor=args.actor, point_id=args.id, phase=args.phase, value=args.value
    )
    return _point_payload(point, _job_rule(store, point.job_id))


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    measurements = cc.add_group(subparsers, "measurement", "measurement points")
    parser = cc.add_leaf(
        measurements, "add", "add a measurement point", cc.fields_handler(_add), actor=True
    )
    parser.add_argument("--job", type=int, required=True)
    cc.add_point_arguments(parser)
    parser.add_argument("--parameter", help="entry-rule parameter for readings")
    parser = cc.add_leaf(measurements, "list", "list points with decisions", _list)
    parser.add_argument("--job", type=int, required=True)
    parser = cc.add_id_leaf(
        measurements, "record", "record a reading", cc.fields_handler(_record), actor=True
    )
    parser.add_argument("--phase", choices=["as_found", "as_left"], required=True)
    parser.add_argument("--value", required=True)
