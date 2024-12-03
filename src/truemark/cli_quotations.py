"""Quotation CLI commands."""

import argparse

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
    return quotations_lines.add_quote_line(
        store,
        actor=args.actor,
        quotation_id=args.quotation,
        instrument_id=args.instrument,
        procedure_id=args.procedure,
        description=args.description,
        unit_price_cents=parse_cents("price", args.price) if args.price else None,
    )


def _accept(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    result = quotations_accept.accept_quotation(
        store, actor=args.actor, quotation_id=args.id, received_on=args.received_on
    )
    return result, f"accepted {result.quotation.code}: jobs {', '.join(result.job_codes)}"


def _expire(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    expired = quotations_accept.expire_quotations(store, actor=args.actor, as_of=args.as_of)
    return {"expired": expired}, f"expired {len(expired)}: {', '.join(expired) or 'none'}"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "quotation", "priced quotations")
    parser = cc.add_leaf(
        group, "create", "create a quotation", cc.fields_handler(_create), actor=True
    )
    parser.add_argument("--code", required=True)
    parser.add_argument("--customer", type=int, required=True)
    parser.add_argument("--issued-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--valid-until", required=True, help="YYYY-MM-DD")
    parser.add_argument("--notes")
    parser = cc.add_leaf(
        group, "add-line", "add a priced line", cc.fields_handler(_add_line), actor=True
    )
    parser.add_argument("--quotation", type=int, required=True)
    parser.add_argument("--instrument", type=int, required=True)
    parser.add_argument("--procedure", type=int)
    parser.add_argument("--price", help="USD amount; defaults to procedure list price")
    parser.add_argument("--description")
    listing = cc.table_handler(
        lambda store, args: quotations_accept.list_quotations(
            store,
            status=_parse_status(args.status) if args.status else None,
            customer_id=args.customer,
            **cc.page_kwargs(args),
        ),
        ["id", "code", "customer_id", "status", "issued_on", "valid_until", "total_cents"],
    )
    parser = cc.add_list_leaf(group, "list quotations", listing)
    parser.add_argument("--status")
    parser.add_argument("--customer", type=int)
    show = cc.fields_handler(lambda store, args: quotations.get_quotation(store, args.id))
    cc.add_id_leaf(group, "show", "show a quotation with lines", show)
    send = cc.fields_handler(
        lambda store, args: quotations_accept.transition_quotation(
            store, actor=args.actor, quotation_id=args.id, target=QuotationStatus.SENT
        )
    )
    cc.add_id_leaf(group, "send", "send a quotation", send, actor=True)
    decline = cc.fields_handler(
        lambda store, args: quotations_accept.transition_quotation(
            store, actor=args.actor, quotation_id=args.id, target=QuotationStatus.DECLINED
        )
    )
    cc.add_id_leaf(group, "decline", "decline a quotation", decline, actor=True)
    parser = cc.add_id_leaf(group, "accept", "accept into jobs", _accept, actor=True)
    parser.add_argument("--received-on", required=True, help="YYYY-MM-DD")
    parser = cc.add_leaf(group, "expire", "expire quotations past validity", _expire, actor=True)
    parser.add_argument("--as-of", required=True, help="YYYY-MM-DD")
