"""Operational metrics CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import metrics
from truemark.store import Store


def _snapshot(store: Store, args: argparse.Namespace) -> metrics.MetricsSnapshot:
    return metrics.collect_metrics(store, as_of=cc.as_of_date(args))


def _prometheus(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    snapshot = _snapshot(store, args)
    return snapshot, metrics.render_prometheus(snapshot).rstrip("\n")


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "metrics", "operational metrics")

    def summary(store: Store, args: argparse.Namespace) -> dict[str, object]:
        snapshot = _snapshot(store, args)
        return {
            "as_of": snapshot.as_of,
            "schema_version": snapshot.schema_version,
            "series": len(snapshot.series),
            "commands_tracked": len(snapshot.commands),
        }

    show = cc.fields_handler(summary)
    parser = cc.add_leaf(group, "show", "metrics snapshot summary", show)
    cc.add_as_of(parser)
    parser = cc.add_leaf(group, "prometheus", "Prometheus text exposition", _prometheus)
    cc.add_as_of(parser)
    series = cc.table_handler(
        lambda store, args: [
            {
                "name": item.name,
                "labels": ",".join(f"{key}={value}" for key, value in item.labels),
                "value": item.value,
            }
            for item in _snapshot(store, args).series
        ],
        cc.cols("name labels value"),
    )
    parser = cc.add_leaf(group, "series", "labelled metric series", series)
    cc.add_as_of(parser)
