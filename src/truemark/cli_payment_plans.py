"""Invoice payment-plan CLI commands.

Agree the schedule with `payment-plan create` against an
issued invoice, then work `payment-plan overdue` each
morning: it names the invoice, the instalment position and
the days late, which is everything the call needs. Pay with
`payment-plan pay` so the money lands in the invoice ledger
in the same transaction as the instalment flips to paid.
"""

import argparse

from truemark import cli_common as cc
from truemark import payment_plans, payment_plans_report

_CREATE_SPEC = "actor invoice_id:invoice code installments# first_due_on interval_days#~30"
_CREATE_SPEC += " created_on:on note?"
_PAY_SPEC = "actor plan_id:id position# method paid_on:on reference?"
_RESCHEDULE_SPEC = "actor plan_id:id position# due_on reason"
_CANCEL_SPEC = "actor plan_id:id cancelled_on:on reason"
_ID_SPEC = "plan_id:id"


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "payment-plan", "invoice payment plans")
    cc.leaves(
        group,
        cc.leaf(
            "create",
            "schedule an issued invoice balance in instalments",
            cc.producer(payment_plans.create_plan, _CREATE_SPEC),
            actor=True,
            on=True,
            required_ids=("--invoice",),
            flags=("--code", "--installments", "--first-due-on"),
            optional_flags=("--interval-days", "--note"),
        ),
        cc.actor_leaf(
            "pay",
            "pay the earliest pending instalment",
            cc.producer(payment_plans.pay_installment, _PAY_SPEC),
            on=True,
            flags=("--position", "--method"),
            optional_flags=("--reference",),
        ),
        cc.actor_leaf(
            "reschedule",
            "move one pending instalment with a reason",
            cc.producer(payment_plans.reschedule_installment, _RESCHEDULE_SPEC),
            flags=("--position", "--due-on", "--reason"),
        ),
        cc.transition(
            "cancel",
            "cancel an active plan, keeping paid history",
            cc.producer(payment_plans.cancel_plan, _CANCEL_SPEC),
            flags=("--reason",),
        ),
        cc.show_leaf(
            "show",
            "show one payment plan",
            cc.producer(payment_plans.get_plan, _ID_SPEC),
        ),
        cc.show_leaf(
            "progress",
            "money-weighted progress of one plan",
            cc.producer(payment_plans_report.plan_progress, _ID_SPEC),
        ),
    )
    cc.tables(
        group,
        cc.table(
            "installments",
            "instalments of one plan in position order",
            lambda store, args: payment_plans.plan_installments(store, args.id),
            "position due_on amount_cents status payment_id paid_on note",
            id_scoped=True,
        ),
        cc.table(
            "list",
            "list payment plans by creation date",
            lambda store, args: payment_plans_report.list_plans(
                store, status=args.status, **cc.page_kwargs(args)
            ),
            "id code invoice_id status created_on created_by closed_on",
            status=True,
            paged=True,
        ),
        cc.table(
            "overdue",
            "pending instalments past their promised date",
            lambda store, args: payment_plans_report.overdue_installments(
                store, as_of=cc.as_of_text(args)
            ),
            "plan_id code invoice_number position due_on amount_cents days_overdue",
            as_of=True,
        ),
    )
    summary = cc.leaf(
        "summary",
        "payment-plan totals across the register",
        lambda store, args: payment_plans_report.plan_summary(store, as_of=cc.as_of_text(args)),
        as_of=True,
    )
    cc.leaves(group, summary)
