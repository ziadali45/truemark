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
    cc.register_leaves(
        group,
        [
            cc.leaf(
                "create",
                "reserve an instrument for a customer or branch",
                _create,
                actor=True,
                note=True,
                required_ids=("--instrument",),
                ids=("--customer", "--branch"),
                flags=("--code", "--rate-kind", "--rate", "--starts-on", "--due-on"),
                optional_flags=("--overdue-rate", "--deposit"),
            )
        ],
    )
    tables = [
        cc.table(
            "list",
            "list instrument loans",
            lambda s, a: loans.list_loans(
                s,
                status=a.status,
                customer_id=a.customer,
                branch_id=a.branch,
                **cc.page_kwargs(a),
            ),
            "id code instrument_id customer_id branch_id status starts_on due_on",
            status=True,
            paged=True,
            ids=("--customer", "--branch"),
        ),
        cc.table(
            "overdue",
            "active loans past their due date",
            lambda s, a: loans_billing.overdue_loans(s, as_of=cc.as_of_text(a)),
            "code instrument_code borrower due_on days_overdue overdue_cents",
            as_of=True,
        ),
        cc.table(
            "summary",
            "loan counts and held deposits by status",
            lambda s, a: loans_billing.loan_summary(s),
            "status loans deposits_held_cents damage_cents",
        ),
    ]
    cc.register_tables(group, tables)
    checkout = cc.producer(loans.checkout_loan, "actor loan_id:id checked_out_on:on")
    cancel = cc.producer(loans.cancel_loan, "actor loan_id:id")
    invoice = cc.producer(loans_billing.invoice_loan, "actor loan_id:id number currency~EGP")
    charges = lambda s, a: loans_billing.charges_for(s, a.id, as_of=a.as_of or None)  # noqa: E731
    cc.register_leaves(
        group,
        [
            cc.leaf("show", "show an instrument loan", cc.producer(loans.get_loan, "loan_id:id")),
            cc.leaf("checkout", "check out a reserved loan", checkout, actor=True, on=True),
            cc.leaf("cancel", "cancel a reservation", cancel, actor=True),
            cc.leaf(
                "return",
                "return an active loan with its condition",
                _return,
                actor=True,
                on=True,
                flags=("--condition",),
                optional_flags=("--damage",),
            ),
            cc.leaf("charges", "charges for a loan", charges, as_of=True),
            cc.leaf(
                "invoice",
                "invoice a returned customer loan",
                invoice,
                actor=True,
                flags=("--number",),
                optional_flags=("--currency",),
            ),
        ],
        id_scoped=True,
    )
