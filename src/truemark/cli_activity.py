"""Audit-trail activity CLI commands."""

import argparse

from truemark import activity
from truemark import cli_common as cc


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "activity", "audit-trail analytics")
    actors = cc.table_handler(
        lambda store, args: activity.actor_activity(store),
        ["actor", "actions", "entity_types", "first_seen", "last_seen"],
    )
    cc.add_leaf(group, "actors", "activity per actor", actors)
    actions = cc.table_handler(
        lambda store, args: activity.action_counts(store),
        ["action", "total", "actors"],
    )
    cc.add_leaf(group, "actions", "counts per action", actions)
    timeline = cc.table_handler(
        lambda store, args: activity.entity_timeline(
            store, entity_type=args.entity_type, entity_id=args.id
        ),
        ["id", "actor", "action", "detail", "created_at"],
    )
    parser = cc.add_id_leaf(group, "entity", "audit story of one entity", timeline)
    cc.add_flags(parser, ("--entity-type",))
    days = cc.table_handler(
        lambda store, args: activity.busiest_days(store, limit=args.limit),
        ["day", "actions", "actors"],
    )
    parser = cc.add_leaf(group, "days", "busiest audit days", days)
    parser.add_argument("--limit", type=int, default=10)
