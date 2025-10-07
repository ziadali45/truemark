"""Instrument loan CLI commands."""

import argparse

from truemark import cli_common as cc
from truemark import loans, loans_billing
from truemark.money import parse_cents
from truemark.store import Store


def _cents(value: str | None, field: str) -> int:
    return parse_cents(field, value) if value else 0


def _create(store: Store, args: argparse.Namespace) -> object:
    return loans.create_loan(
        store,
        actor=args.actor,
        code=args.code,
        instrument_id=args.instrument,
        customer_id=args.customer,
        branch_id=args.branch,
        rate_kind=args.rate_kind,
        rate_cents=parse_cents("rate", args.rate),
        starts_on=args.starts_on,
        due_on=args.due_on,
        overdue_rate_cents=_cents(args.overdue_rate, "overdue_rate"),
        deposit_cents=_cents(args.deposit, "deposit"),
        note=args.note,
    )


def _return(store: Store, args: argparse.Namespace) -> object:
    return loans.return_loan(
        store,
        actor=args.actor,
        loan_id=args.id,
        returned_on=args.on,
        condition=args.condition,
        damage_cents=_cents(args.damage, "damage"),
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "loan", "instrument loans and rentals")
    cc.add_leaf(
        group,
        "create",
        "reserve an instrument for a customer or branch",
        cc.fields_handler(_create),
        actor=True,
        note=True,
        required_ids=("--instrument",),
        ids=("--customer", "--branch"),
        flags=("--code", "--rate-kind", "--rate", "--starts-on", "--due-on"),
        optional_flags=("--overdue-rate", "--deposit"),
    )
    listing = cc.table_handler(
        lambda store, args: loans.list_loans(
            store,
            status=args.status,
            customer_id=args.customer,
            branch_id=args.branch,
            **cc.page_kwargs(args),
        ),
        cc.cols("id code instrument_id customer_id branch_id status starts_on due_on"),
    )
    cc.add_list_leaf(
        group, "list instrument loans", listing, status=True, ids=("--customer", "--branch")
    )
    cc.add_show_leaf(group, "show an instrument loan", loans.get_loan)
    checkout = cc.producer(loans.checkout_loan, "actor loan_id:id checked_out_on:on")
    cc.add_id_leaf(
        group,
        "checkout",
        "check out a reserved loan",
        cc.fields_handler(checkout),
        actor=True,
        on=True,
    )
    cancel = cc.producer(loans.cancel_loan, "actor loan_id:id")
    cc.add_id_leaf(group, "cancel", "cancel a reservation", cc.fields_handler(cancel), actor=True)
    cc.add_id_leaf(
        group,
        "return",
        "return an active loan with its condition",
        cc.fields_handler(_return),
        actor=True,
        on=True,
        flags=("--condition",),
        optional_flags=("--damage",),
    )
    charges = cc.fields_handler(
        lambda store, args: loans_billing.charges_for(store, args.id, as_of=args.as_of or None)
    )
    cc.add_id_leaf(group, "charges", "charges for a loan", charges, as_of=True)
    invoice = cc.producer(loans_billing.invoice_loan, "actor loan_id:id number currency~EGP")
    cc.add_id_leaf(
        group,
        "invoice",
        "invoice a returned customer loan",
        cc.fields_handler(invoice),
        actor=True,
        flags=("--number",),
        optional_flags=("--currency",),
    )
    cc.add_table_leaf(
        group,
        "overdue",
        "active loans past their due date",
        lambda store, args: loans_billing.overdue_loans(store, as_of=cc.as_of_text(args)),
        cc.cols("code instrument_code borrower due_on days_overdue overdue_cents"),
        as_of=True,
    )
    cc.add_table_leaf(
        group,
        "summary",
        "loan counts and held deposits by status",
        lambda store, args: loans_billing.loan_summary(store),
        cc.cols("status loans deposits_held_cents damage_cents"),
    )
