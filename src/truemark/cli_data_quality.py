"""Data-quality CLI: rules over the register, runs, findings.

Start from `data-quality catalog` to see what a rule may
measure, bind checks with `data-quality rule-create`, and
preview with `data-quality preview` before the first
`data-quality evaluate` stores a run. Findings are worked
from the run snapshot: acknowledge to claim, resolve when
the data is fixed, waive with a reason when it is accepted.
"""

import argparse

from truemark import cli_common as cc
from truemark import data_quality as dq
from truemark.data_quality_checks import CHECKS

_CREATE = (
    "actor code entity_kind:entity check_kind:check severity~medium"
    " threshold_days:threshold#~0 created_on:on note?"
)
_RETUNE = "actor rule_id:id severity threshold_days:threshold# note"
_ID = "rule_id:id"
_FINDING = "actor finding_id:id on note"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "data-quality", "data quality rules and findings")
    cc.leaves(
        group,
        cc.leaf(
            "rule-create",
            "bind a catalogue check to a severity and threshold",
            cc.producer(dq.create_rule, _CREATE),
            actor=True,
            flags=("--code", "--entity", "--check"),
            optional_flags=("--severity", "--threshold", "--on", "--note"),
        ),
        cc.actor_leaf(
            "rule-activate",
            "include a rule in evaluation",
            cc.producer(dq.set_rule_active, "actor rule_id:id active=true"),
        ),
        cc.actor_leaf(
            "rule-deactivate",
            "exclude a rule from evaluation",
            cc.producer(dq.set_rule_active, "actor rule_id:id active=false"),
        ),
        cc.actor_leaf(
            "rule-retune",
            "change a rule severity or threshold",
            cc.producer(dq.retune_rule, _RETUNE),
            optional_flags=("--severity", "--threshold", "--note"),
        ),
        cc.show_leaf("rule-show", "show one data quality rule", cc.producer(dq.get_rule, _ID)),
    )
    cc.tables(
        group,
        cc.table(
            "catalog",
            "checks a rule may bind, by entity kind",
            lambda store, args: list(CHECKS),
            "entity_kind check_kind uses_threshold description",
        ),
        cc.table(
            "rules",
            "list data quality rules",
            lambda store, args: dq.list_rules(
                store,
                entity_kind=args.entity,
                severity=args.severity,
                active_only=args.active_only,
                **cc.page_kwargs(args),
            ),
            "id code entity_kind check_kind severity threshold_days active",
            paged=True,
            active_only=True,
            optional_flags=("--entity", "--severity"),
        ),
        cc.table(
            "preview",
            "what one rule would flag, without storing a run",
            lambda store, args: dq.preview_rule(store, args.id, as_of=cc.as_of_text(args)),
            "entity_kind entity_id entity_code age_days detail",
            id_scoped=True,
            as_of=True,
        ),
    )
