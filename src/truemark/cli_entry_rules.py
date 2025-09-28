"""Measurement entry-rule CLI commands."""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark import entry_rules as rules
from truemark.errors import PartialError
from truemark.store import Store

Args = argparse.Namespace
_CREATE = "actor code parameter minimum:min maximum:max unit resolution sig_digits note?"


def _update(store: Store, args: Args) -> rules.EntryRule:
    return rules.update_rule(
        store,
        actor=args.actor,
        rule_id=args.id,
        minimum=args.min,
        maximum=args.max,
        resolution=args.resolution,
        sig_digits=args.sig_digits,
        note=args.note,
    )


def _check(store: Store, args: Args) -> tuple[object, str]:
    check = rules.check_entry(store, parameter=args.parameter, unit=args.unit, value=args.value)
    payload, text = cc.fields_outcome(check)
    if not check.ok:
        raise PartialError(
            f"entry check failed: {'; '.join(check.violations)}", payload=payload, text=text
        )
    return payload, text


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "entry-rule", "measurement data-entry rules")
    create = cc.producer(rules.create_rule, _CREATE)
    opts: dict[str, Any] = {"actor": True, "note": True}
    opts["flags"] = ("--code", "--parameter", "--min", "--max", "--unit")
    opts["optional_flags"] = ("--resolution",)
    parsers = cc.register_leaves(group, [cc.leaf("create", "create a rule", create, **opts)])
    parsers["create"].add_argument("--sig-digits", type=int)
    listing = cc.table_handler(
        lambda s, a: rules.list_rules(
            s, parameter=a.parameter, active_only=a.active_only, **cc.page_kwargs(a)
        ),
        cc.cols("id code parameter range_low range_high unit resolution sig_digits active"),
    )
    parser = cc.add_list_leaf(group, "list entry rules", listing, active_only=True)
    parser.add_argument("--parameter")
    cc.add_show_leaf(group, "show one entry rule", rules.get_rule)
    update = cc.add_id_leaf(
        group,
        "update",
        "revise a rule",
        cc.fields_handler(_update),
        actor=True,
        note=True,
        optional_flags=("--min", "--max", "--resolution"),
    )
    update.add_argument("--sig-digits", type=int)
    deactivate = cc.fields_handler(
        lambda s, a: rules.set_rule_active(s, actor=a.actor, rule_id=a.id, active=False)
    )
    cc.add_id_leaf(group, "deactivate", "deactivate a rule", deactivate, actor=True)
    check_opts: dict[str, Any] = {"flags": ("--parameter", "--unit", "--value")}
    cc.add_leaf(group, "check", "dry-run a reading against its rule", _check, **check_opts)
