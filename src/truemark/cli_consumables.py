"""Consumables inventory and customer asset register CLI commands."""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark import consumables as items
from truemark import consumables_report as report
from truemark import consumables_stock as stock
from truemark import customer_assets as assets
from truemark.store import Store

Args = argparse.Namespace

_CREATE = "actor code name unit reorder_level branch_id:branch note?"
_MOVE = (
    "actor item_id:id kind quantity occurred_on:on reason? job_id:job unit_cost_cents expires_on"
)
_SNAP = "actor code customer_id:customer declared_on:on source~recorded note?"
_DECLARE = "actor snapshot_id:id serial instrument_type:type? description?"
_RESOLVE = "actor snapshot_id:id serial kind resolution resolved_on:on"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "consumable", "consumables inventory")
    opts: dict[str, Any] = {"actor": True, "note": True, "ids": ("--branch",)}
    opts["flags"] = ("--code", "--name", "--unit")
    create = cc.producer(items.create_item, _CREATE)
    parsers = cc.register_leaves(group, [cc.leaf("create", "create an item", create, **opts)])
    parsers["create"].add_argument("--reorder-level", type=int, default=0)
    id_leaves = []
    move = cc.producer(stock.record_movement, _MOVE)
    for verb in stock.MOVEMENT_KINDS:
        id_leaves.append(cc.leaf(verb, f"record a {verb} movement", move, actor=True, on=True))
    parsers = cc.register_leaves(group, id_leaves, id_scoped=True)
    for verb in stock.MOVEMENT_KINDS:
        parser = parsers[verb]
        parser.set_defaults(kind=verb)
        parser.add_argument("--quantity", type=int, required=True)
        for flag in ("--reason", "--expires-on"):
            parser.add_argument(flag)
        for flag in ("--job", "--unit-cost-cents"):
            parser.add_argument(flag, type=int)

    def expiring(s: Store, a: Args) -> Any:
        return report.expiring_lots(s, as_of=cc.as_of_text(a), within_days=a.within_days)

    stock_rows = lambda s, a: report.stock_report(s)  # noqa: E731
    low_rows = lambda s, a: report.low_stock(s)  # noqa: E731
    soon = {"as_of": True, "within_days": 30}
    rows: list[tuple[str, str, Any, str, dict[str, Any]]] = [
        ("stock", "stock and valuation", stock_rows, "code balance low value_cents", {}),
        ("low-stock", "at or below reorder level", low_rows, "code balance reorder_level", {}),
        ("expiring", "lots expiring soon", expiring, "code expires_on days_left", soon),
    ]
    cc.register_tables(group, [cc.table(v, h, fn, cols, **o) for v, h, fn, cols, o in rows])
    cc.add_show_leaf(group, "show one item", items.get_item)
    movements = lambda s, a: stock.list_movements(s, a.id, kind=a.kind)  # noqa: E731
    cc.add_id_table_leaf(
        group,
        "movements",
        "stock movements for an item",
        movements,
        cc.cols("id kind quantity occurred_on reason job_id expires_on"),
        optional_flags=("--kind",),
    )

    def reorder(s: Store, a: Args) -> Any:
        return report.reorder_report(
            s, as_of=cc.as_of_text(a), window_days=a.window_days, lead_days=a.lead_days
        )

    parser = cc.add_table_leaf(
        group,
        "reorder",
        "items to reorder by usage rate",
        reorder,
        cc.cols(
            "code balance reorder_level issued_in_window days_of_cover"
            " suggested_qty estimated_cost_cents"
        ),
        as_of=True,
    )
    parser.add_argument("--window-days", type=int, default=90)
    parser.add_argument("--lead-days", type=int, default=14)
    group = cc.add_group(subparsers, "customer-asset", "customer asset register")
    opts = {"actor": True, "on": True, "note": True, "flags": ("--code",)}
    opts.update(required_ids=("--customer",), optional_flags=("--source",))
    snap = cc.producer(assets.create_snapshot, _SNAP)
    cc.register_leaves(group, [cc.leaf("snapshot-create", "record a snapshot", snap, **opts)])
    opts = {"actor": True, "flags": ("--serial",), "optional_flags": ("--type", "--description")}
    declare = cc.producer(assets.add_declared_asset, _DECLARE)
    id_leaves = [cc.leaf("declare", "add a declared asset", declare, **opts)]
    opts = {"actor": True, "on": True, "flags": ("--serial", "--kind", "--resolution")}
    resolve = cc.producer(assets.resolve_discrepancy, _RESOLVE)
    id_leaves.append(cc.leaf("resolve", "resolve a discrepancy", resolve, **opts))
    cc.register_leaves(group, id_leaves, id_scoped=True)
    reconcile = lambda s, a: assets.reconcile(s, a.id)  # noqa: E731
    cols = "serial kind instrument_code resolved"
    table = cc.table("reconcile", "reconcile vs on file", reconcile, cols)
    cc.register_tables(group, [table], id_scoped=True)
