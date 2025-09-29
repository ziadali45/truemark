"""Procedure execution checklist CLI commands."""

import argparse
from typing import Any

from truemark import checklists as templates
from truemark import checklists_execution as execution
from truemark import checklists_report as report
from truemark import cli_common as cc
from truemark.store import Store

Args = argparse.Namespace
_CREATE = "actor code procedure_id:procedure name note?"


def _add_step(store: Store, args: Args) -> templates.ChecklistStep:
    return templates.add_step(
        store,
        actor=args.actor,
        template_id=args.id,
        title=args.title,
        instruction=args.instruction or "",
        required=not args.optional,
        position=args.position,
    )


def _sign(store: Store, args: Args) -> execution.ChecklistSignoff:
    return execution.sign_step(
        store,
        actor=args.actor,
        job_checklist_id=args.id,
        step_id=args.step,
        result=args.result,
        on=args.on,
        note=args.note or "",
    )


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    group = cc.add_group(subparsers, "checklist", "procedure execution checklists")
    create = cc.producer(templates.create_template, _CREATE)
    opts: dict[str, Any] = {"actor": True, "note": True, "required_ids": ("--procedure",)}
    opts["flags"] = ("--code", "--name")
    cc.register_leaves(group, [cc.leaf("template-create", "create a template", create, **opts)])
    cc.add_table_leaf(
        group,
        "templates",
        "list checklist templates",
        lambda s, a: templates.list_templates(
            s, procedure_id=a.procedure, active_only=a.active_only, **cc.page_kwargs(a)
        ),
        cc.cols("id code procedure_id name active created_by"),
        paged=True,
        active_only=True,
        ids=("--procedure",),
    )
    deactivate = cc.fields_handler(
        lambda s, a: templates.set_template_active(s, actor=a.actor, template_id=a.id, active=False)
    )
    cc.add_id_leaf(group, "template-deactivate", "deactivate a template", deactivate, actor=True)
    step = cc.add_id_leaf(
        group,
        "step-add",
        "add an ordered step",
        cc.fields_handler(_add_step),
        actor=True,
        flags=("--title",),
        optional_flags=("--instruction",),
    )
    step.add_argument("--position", type=int)
    step.add_argument("--optional", action="store_true", help="step is not required")
    steps = cc.table_handler(
        lambda s, a: templates.list_steps(s, a.id),
        cc.cols("id position title required instruction"),
    )
    cc.add_id_leaf(group, "steps", "list template steps in order", steps)
    start = cc.producer(templates.start_checklist, "actor job_id:job template_id:template on")
    opts = {"actor": True, "on": True, "required_ids": ("--job", "--template")}
    cc.register_leaves(group, [cc.leaf("start", "start a checklist on a job", start, **opts)])
    sign = cc.add_id_leaf(
        group,
        "sign",
        "sign a step off",
        cc.fields_handler(_sign),
        actor=True,
        on=True,
        note=True,
        flags=("--result",),
    )
    sign.add_argument("--step", type=int, required=True)
    progress_cols = "job_checklist_id job_code template_code status outstanding_steps next_step"
    status = cc.table_handler(lambda s, a: report.job_progress(s, a.job), cc.cols(progress_cols))
    parser = cc.add_leaf(group, "status", "checklist progress for a job", status)
    parser.add_argument("--job", type=int, required=True)
    open_rows = cc.table_handler(
        lambda s, a: report.open_checklists(s, as_of=a.as_of), cc.cols(progress_cols)
    )
    cc.add_leaf(group, "report", "open checklists, oldest first", open_rows, as_of=True)
