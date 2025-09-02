"""Sales tax CLI commands: lab rate, jurisdictions, profiles, preview."""

import argparse
from datetime import date
from typing import Any

from truemark import cli_common as cc
from truemark import tax
from truemark import tax_jurisdictions as tj
from truemark.dates import parse_date
from truemark.errors import NotFoundError
from truemark.store import Store

Args = argparse.Namespace


def _rate(store: Store, args: Args) -> dict[str, object]:
    if args.rate is None:
        return {"tax_rate_pct": tax.tax_rate(store)}
    return {"tax_rate_pct": tax.set_tax_rate(store, actor=args.actor, rate_pct=args.rate)}


def _profile(store: Store, args: Args) -> object:
    found = tj.customer_tax_profile(store, args.customer)
    if found is None:
        raise NotFoundError(f"customer {args.customer} has no tax profile")
    return found


def _preview(store: Store, args: Args) -> object:
    on = parse_date("on", args.on) if args.on else date.today()
    return tj.resolve_tax(store, args.customer, on=on, subtotal_cents=args.subtotal_cents)


def _create(store: Store, args: Args) -> Any:
    fields = {"actor": args.actor, "code": args.code, "name": args.name, "note": args.note}
    return tj.create_jurisdiction(store, **fields)


def _rate_add(store: Store, args: Args) -> Any:
    fields = {"actor": args.actor, "jurisdiction_id": args.jurisdiction, "kind": args.kind}
    fields.update(rate_pct=args.rate, effective_from=args.from_date, effective_to=args.to_date)
    return tj.add_rate_period(store, note=args.note, **fields)


def _profile_set(store: Store, args: Args) -> Any:
    fields = {"actor": args.actor, "customer_id": args.customer}
    fields.update(jurisdiction_id=args.jurisdiction, rate_kind=args.kind or "standard")
    fields.update(exemption_ref=args.exemption_ref, exemption_expires_on=args.exemption_expires)
    return tj.set_customer_tax_profile(store, note=args.note, **fields)


def _jurisdictions(store: Store, args: Args) -> Any:
    return tj.list_jurisdictions(store, active_only=args.active_only, **cc.page_kwargs(args))


def _rates(store: Store, args: Args) -> Any:
    return tj.list_rate_periods(store, args.jurisdiction, kind=args.kind)


def _report(store: Store, args: Args) -> Any:
    return tj.tax_report_by_jurisdiction(store, start=args.start, end=args.end)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "tax", "sales tax settings and jurisdictions")
    leaves: list[tuple[str, str, Any, dict[str, Any]]] = []
    leaves.append(("rate", "show or set the lab default tax rate", _rate, {"actor": True}))
    opts: dict[str, Any] = {"actor": True, "note": True, "flags": ("--code", "--name")}
    leaves.append(("jurisdiction-create", "create a tax jurisdiction", _create, opts))
    opts = {"actor": True, "note": True, "required_ids": ("--jurisdiction",)}
    opts["flags"] = ("--kind", "--rate")
    leaves.append(("rate-add", "add a dated jurisdiction rate period", _rate_add, opts))
    opts = {"actor": True, "note": True, "required_ids": ("--customer", "--jurisdiction")}
    opts["optional_flags"] = ("--kind", "--exemption-ref", "--exemption-expires")
    leaves.append(("profile-set", "assign a customer to a jurisdiction", _profile_set, opts))
    cust_opts: dict[str, Any] = {"required_ids": ("--customer",)}
    leaves.append(("profile", "show a customer tax profile", _profile, cust_opts))
    leaves.append(("preview", "preview tax determination", _preview, cust_opts))
    parsers = {}
    for verb, help_text, produce, leaf_opts in leaves:
        parsers[verb] = cc.add_leaf(group, verb, help_text, cc.fields_handler(produce), **leaf_opts)
    parsers["rate"].add_argument("--rate", help="percent, e.g. 14 or 7.5; omit to show")
    parsers["rate-add"].add_argument("--from", dest="from_date", required=True, help="YYYY-MM-DD")
    parsers["rate-add"].add_argument("--to", dest="to_date", help="YYYY-MM-DD; omit if open-ended")
    parsers["preview"].add_argument("--on", help="YYYY-MM-DD (default today)")
    parsers["preview"].add_argument("--subtotal-cents", type=int, default=0)
    tables: list[tuple[str, str, Any, str, dict[str, Any]]] = []
    cols = "id code name active created_by"
    tables.append(
        (
            "jurisdictions",
            "list tax jurisdictions",
            _jurisdictions,
            cols,
            {"paged": True, "active_only": True},
        )
    )
    cols = "id kind rate_pct effective_from effective_to created_by"
    tables.append(
        (
            "rates",
            "rate periods for a jurisdiction",
            _rates,
            cols,
            {"required_ids": ("--jurisdiction",), "optional_flags": ("--kind",)},
        )
    )
    cols = (
        "jurisdiction_code period invoices subtotal_cents tax_cents"
        " exempt_invoices expired_certificates"
    )
    tables.append(("report", "tax by jurisdiction and month", _report, cols, {}))
    for verb, help_text, produce, columns, table_opts in tables:
        parser = cc.add_table_leaf(group, verb, help_text, produce, cc.cols(columns), **table_opts)
        if verb == "report":
            cc.add_date_range(parser)
    for verb, active in (("jurisdiction-activate", True), ("jurisdiction-deactivate", False)):
        produce = lambda store, args, active=active: tj.set_jurisdiction_active(  # noqa: E731
            store, actor=args.actor, jurisdiction_id=args.id, active=active
        )
        help_text = f"{verb.rsplit('-', 1)[1]} a jurisdiction"
        cc.add_transition_leaf(group, verb, help_text, produce, on=False)
