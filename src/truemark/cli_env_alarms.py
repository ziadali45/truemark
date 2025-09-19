"""Environmental alarm CLI leaves (under ``environment``).

Rules, evaluation and events share the environment group with
the readings they consume; evaluation is its own cron-friendly leaf.
"""

import argparse
from collections.abc import Callable
from typing import Any

from truemark import cli_common as cc
from truemark import env_alarm_events, env_alarms
from truemark.dates import parse_date
from truemark.store import Store

Args = argparse.Namespace


def _create_rule(store: Store, args: Args) -> Any:
    """Bounds are optional individually; the domain requires one.

    Severity defaults to warning here so the common case stays a
    short command, while critical rules state it explicitly.
    """
    return env_alarms.create_rule(
        store,
        actor=args.actor,
        code=args.code,
        location=args.location,
        temp_min_c=args.temp_min,
        temp_max_c=args.temp_max,
        humidity_min_pct=args.humidity_min,
        humidity_max_pct=args.humidity_max,
        severity=args.severity or "warning",
        sustained_count=args.sustained,
        note=args.note,
    )


def _evaluate(store: Store, args: Args) -> Any:
    """Counts plus the events this evaluation opened or resolved.

    Still-open alarms are counted but not listed, so a cron run
    that changes nothing prints a quiet all-zero summary. The
    actor is recorded on auto-resolutions as who ran evaluation.
    """
    result = env_alarms.evaluate_alarms(
        store,
        actor=args.actor,
        location=args.location,
        as_of=parse_date("as_of", args.as_of) if args.as_of else None,
    )
    return {
        "opened": result.opened,
        "resolved": result.resolved,
        "still_open": result.still_open,
        "events": list(result.events),
    }


def _rules(store: Store, args: Args) -> Any:
    page = cc.page_kwargs(args)
    return env_alarms.list_rules(
        store, location=args.location, severity=args.severity, active_only=args.active_only, **page
    )


def _alarms(store: Store, args: Args) -> Any:
    paging = cc.page_kwargs(args)
    return env_alarm_events.list_events(
        store, status=args.status, location=args.location, severity=args.severity, **paging
    )


def register(group: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    bound_flags = ("--temp-min", "--temp-max", "--humidity-min", "--humidity-max")
    parser = cc.add_leaf(
        group,
        "alarm-rule-create",
        "create an alarm rule for a location",
        cc.fields_handler(_create_rule),
        actor=True,
        flags=("--code", "--location"),
        optional_flags=(*bound_flags, "--severity", "--note"),
    )
    parser.add_argument("--sustained", type=int, default=1, help="consecutive breaches to open")
    cc.add_table_leaf(
        group,
        "alarm-rules",
        "list alarm rules",
        _rules,
        cc.cols("id code location severity sustained_count active"),
        paged=True,
        active_only=True,
        optional_flags=("--location", "--severity"),
    )
    cc.add_id_leaf(
        group,
        "alarm-rule-retire",
        "retire an alarm rule",
        cc.fields_handler(
            lambda store, args: env_alarms.set_rule_active(
                store, actor=args.actor, rule_id=args.id, active=False
            )
        ),
        actor=True,
    )
    cc.add_leaf(
        group,
        "alarm-evaluate",
        "evaluate rules against recorded readings",
        cc.fields_handler(_evaluate),
        actor=True,
        as_of=True,
        optional_flags=("--location",),
    )
    cc.add_table_leaf(
        group,
        "alarms",
        "alarm event history, newest first",
        _alarms,
        cc.cols("id rule_id location severity status opened_on breach_count detail"),
        paged=True,
        status=True,
        optional_flags=("--location", "--severity"),
    )
    transitions: tuple[tuple[str, str, Callable[..., Any], bool], ...] = (
        ("alarm-ack", "acknowledge a live alarm", env_alarm_events.acknowledge_event, False),
        ("alarm-resolve", "manually resolve a live alarm", env_alarm_events.resolve_event, True),
    )
    for verb, help_text, func, note_required in transitions:

        def _produce(store: Store, args: Args, _func: Callable[..., Any] = func) -> Any:
            return _func(store, actor=args.actor, event_id=args.id, on=args.on, note=args.note)

        cc.add_transition_leaf(
            group,
            verb,
            help_text,
            _produce,
            note=not note_required,
            note_required=note_required,
        )
    cc.add_table_leaf(
        group,
        "alarm-summary",
        "live alarms by severity, location and age",
        lambda store, args: env_alarm_events.alarm_summary(store, as_of=cc.as_of_date(args)),
        cc.cols("dimension bucket events oldest_opened_on"),
        as_of=True,
    )
