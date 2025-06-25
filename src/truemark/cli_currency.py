"""Currency and exchange-rate CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import currency
from truemark.store import Store


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "currency", "exchange rates and conversion")
    record = cc.fields_handler(
        lambda store, args: currency.set_rate(
            store,
            actor=args.actor,
            from_currency=args.from_currency,
            to_currency=args.to_currency,
            rate=args.rate,
            effective_on=args.on,
        )
    )
    cc.add_leaf(
        group,
        "set-rate",
        "record an exchange rate",
        record,
        actor=True,
        on=True,
        flags=("--from-currency", "--to-currency", "--rate"),
    )
    parser = cc.add_listing_leaf(
        group,
        "list exchange rates",
        lambda store, args: currency.list_rates(store, **cc.page_kwargs(args)),
        ["id", "from_currency", "to_currency", "rate", "effective_on", "recorded_by"],
    )

    def convert(store: Store, args: argparse.Namespace) -> object:
        return {
            "amount_cents": args.amount_cents,
            "from_currency": args.from_currency,
            "to_currency": args.to_currency,
            "converted_cents": currency.convert_cents(
                store,
                amount_cents=args.amount_cents,
                from_currency=args.from_currency,
                to_currency=args.to_currency,
                on=cc.as_of_text(args),
            ),
        }

    parser = cc.add_leaf(
        group,
        "convert",
        "convert an amount between currencies",
        cc.fields_handler(convert),
        as_of=True,
        flags=("--from-currency", "--to-currency"),
    )
    parser.add_argument("--amount-cents", type=int, required=True)
    outstanding = cc.table_handler(
        lambda store, args: currency.outstanding_by_currency(
            store, base_currency=args.base, as_of=cc.as_of_text(args)
        ),
        ["currency", "invoices", "total_cents", "base_currency", "converted_cents"],
    )
    parser = cc.add_leaf(group, "outstanding", "issued totals by currency", outstanding, as_of=True)
    parser.add_argument("--base", default="EGP")
