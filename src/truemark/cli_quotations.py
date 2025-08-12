"""Quotation CLI commands."""

import argparse
from typing import Any

from truemark import cli_common as cc
from truemark import quotations, quotations_accept, quotations_lines
from truemark.errors import ValidationError
from truemark.money import parse_cents
from truemark.quotations import QuotationStatus
from truemark.store import Store


def _parse_status(value: str) -> QuotationStatus:
    try:
        return QuotationStatus(value.strip().lower())
    except ValueError:
        names = ", ".join(status.value for status in QuotationStatus)
        raise ValidationError(f"status must be one of: {names}; got {value!r}") from None


def _create(store: Store, args: argparse.Namespace) -> object:
    return quotations.create_quotation(
        store,
        actor=args.actor,
        code=args.code,
        customer_id=args.customer,
        issued_on=args.issued_on,
        valid_until=args.valid_until,
        notes=args.notes,
    )


def _add_line(store: Store, args: argparse.Namespace) -> object:
    cents = parse_cents("price", args.price) if args.price else None
    return quotations_lines.add_quote_line(
        store,
        actor=args.actor,
        quotation_id=args.quotation,
        instrument_id=args.instrument,
        procedure_id=args.procedure,
        description=args.description,
        unit_price_cents=cents,
    )


def _accept(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    result = quotations_accept.accept_quotation(
        store, actor=args.actor, quotation_id=args.id, received_on=args.received_on
    )
    return result, f"accepted {result.quotation.code}: jobs {', '.join(result.job_codes)}"


def _expire(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    expired = quotations_accept.expire_quotations(store, actor=args.actor, as_of=args.as_of)
    return {"expired": expired}, f"expired {len(expired)}: {', '.join(expired) or 'none'}"


def _transition(target: QuotationStatus) -> Any:
    def handler(store: Store, args: argparse.Namespace) -> Any:
        return quotations_accept.transition_quotation(
            store, actor=args.actor, quotation_id=args.id, target=target
        )

    return handler


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "quotation", "priced quotations")
    cc.add_leaf(
        group,
        "create",
        "create a quotation",
        cc.fields_handler(_create),
        actor=True,
        required_ids=("--customer",),
        flags=("--code", "--issued-on", "--valid-until"),
        optional_flags=("--notes",),
    )
    cc.add_leaf(
        group,
        "add-line",
        "add a priced line",
        cc.fields_handler(_add_line),
        actor=True,
        required_ids=("--quotation", "--instrument"),
        ids=("--procedure",),
        optional_flags=("--price", "--description"),
    )
    cc.add_leaf(
        group,
        "list",
        "list quotations",
        cc.table_handler(
            lambda store, args: quotations_accept.list_quotations(
                store,
                status=_parse_status(args.status) if args.status else None,
                customer_id=args.customer,
                **cc.page_kwargs(args),
            ),
            cc.cols("id code customer_id status issued_on valid_until total_cents"),
        ),
        paged=True,
        status=True,
        ids=("--customer",),
    )
    cc.add_show_leaf(group, "show a quotation with lines", quotations.get_quotation)
    for verb, target in (("send", QuotationStatus.SENT), ("decline", QuotationStatus.DECLINED)):
        cc.add_transition_leaf(
            group,
            verb,
            f"{verb} a quotation",
            _transition(target),
            on=False,
        )
    cc.add_id_leaf(
        group, "accept", "accept into jobs", _accept, actor=True, flags=("--received-on",)
    )
    cc.add_leaf(
        group, "expire", "expire quotations past validity", _expire, actor=True, flags=("--as-of",)
    )
