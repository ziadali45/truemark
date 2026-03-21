"""Backup, verify and restore CLI commands.

Backups are consistent snapshots that can be verified, inventoried
and compared table by table; a restore drill proves a backup
opens cleanly before it is ever needed for real.
"""

import argparse
from pathlib import Path

from truemark import backup_audit, backup_verification
from truemark import cli_common as cc
from truemark.backup import BackupInfo, create_backup, restore_backup, verify_backup
from truemark.cli_common import add_group, add_leaf, fields_outcome, table_outcome
from truemark.store import Store


def _describe(info: BackupInfo, verb: str) -> tuple[object, str]:
    return info, f"{verb}: {info.path} (schema {info.schema_version}, {info.customers} customers)"


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    info = create_backup(store, actor=args.actor, destination=Path(args.output), force=args.force)
    return _describe(info, "backup written")


def _verify(args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(verify_backup(Path(args.file)))


def _inventory(args: argparse.Namespace) -> tuple[object, str]:
    rows = backup_audit.table_inventory(Path(args.file))
    return table_outcome(rows, cc.cols("table rows"))


def _compare(args: argparse.Namespace) -> tuple[object, str]:
    rows = backup_audit.compare_backups(Path(args.before), Path(args.after))
    return table_outcome(rows, cc.cols("table before_rows after_rows delta"))


def _drill(args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(backup_audit.restore_drill(Path(args.file)))


def _restore(args: argparse.Namespace) -> tuple[object, str]:
    info = restore_backup(Path(args.from_file), Path(args.db), actor=args.actor, force=args.force)
    return _describe(info, "database restored")


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    backups = add_group(subparsers, "backup", "database backup")
    parser = add_leaf(
        backups, "create", "write a consistent backup", _create, actor=True, flags=("--output",)
    )
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    add_leaf(
        backups, "verify", "verify a backup file", None, raw_handler=_verify, flags=("--file",)
    )
    for name, help_text, handler in (
        ("inventory", "row counts per table in a backup", _inventory),
        ("drill", "restore a backup into scratch and verify", _drill),
    ):
        add_leaf(backups, name, help_text, None, raw_handler=handler, flags=("--file",))
    add_leaf(
        backups,
        "compare",
        "diff two backups",
        None,
        raw_handler=_compare,
        flags=("--before", "--after"),
    )
    parser = add_leaf(
        subparsers,
        "restore",
        "restore the database from a backup",
        None,
        actor=True,
        raw_handler=_restore,
    )
    parser.add_argument("--from", dest="from_file", required=True, help="backup file")
    parser.add_argument(
        "--force", action="store_true", help="replace the target database if it exists"
    )
    _register_verification(backups)


def _register_verification(
    group: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Verification schedules and drill tracking beside backup files."""
    schedule_spec = "actor code label location cadence_days:cadence_days# starts_on:on owner note?"
    drill_spec = (
        "actor schedule_id:id drilled_on:on outcome"
        " schema_version:schema_version#? duration_minutes:duration_minutes#~0 note?"
    )
    parsers = cc.leaves(
        group,
        cc.leaf(
            "verify-schedule-create",
            "schedule recurring backup verification",
            cc.producer(backup_verification.create_schedule, schedule_spec),
            actor=True,
            on=True,
            note=True,
            flags=("--code", "--label", "--location", "--cadence-days"),
        ),
        cc.transition(
            "verify-schedule-deactivate",
            "retire a verification schedule",
            cc.producer(backup_verification.deactivate_schedule, "actor schedule_id:id"),
            on=False,
        ),
        cc.transition(
            "drill-record",
            "record a backup verification drill result",
            cc.producer(backup_verification.record_drill, drill_spec),
            flags=("--outcome",),
            note=True,
        ),
    )
    parsers["verify-schedule-create"].add_argument("--owner")
    parsers["drill-record"].add_argument("--schema-version")
    parsers["drill-record"].add_argument("--duration-minutes")
    due_columns = (
        "schedule_code label owner cadence_days last_passed_on last_outcome"
        " next_due_on days_overdue state"
    )
    cc.tables(
        group,
        cc.table(
            "verify-schedules",
            "list backup verification schedules",
            lambda store, args: backup_verification.list_schedules(
                store, active_only=args.active_only, **cc.page_kwargs(args)
            ),
            "id code label location cadence_days owner starts_on active",
            active_only=True,
            paged=True,
        ),
        cc.table(
            "drills",
            "list backup drill results",
            lambda store, args: backup_verification.list_drills(
                store, schedule_id=args.schedule, outcome=args.outcome, **cc.page_kwargs(args)
            ),
            "id schedule_id drilled_on outcome schema_version duration_minutes performed_by",
            paged=True,
            ids=("--schedule",),
            optional_flags=("--outcome",),
        ),
        cc.table(
            "verify-due",
            "verification schedules with next proof dates",
            lambda store, args: backup_verification.verification_due(
                store, as_of=cc.as_of_text(args)
            ),
            due_columns,
            as_of=True,
        ),
        cc.table(
            "verify-overdue",
            "overdue backup verification alerts",
            lambda store, args: backup_verification.overdue_alerts(
                store, as_of=cc.as_of_text(args)
            ),
            "schedule_code label owner cadence_days last_passed_on"
            " last_outcome next_due_on days_overdue state",
            as_of=True,
        ),
        cc.table(
            "verify-summary",
            "verification schedule counts by state",
            lambda store, args: backup_verification.verification_summary(
                store, as_of=cc.as_of_text(args)
            ),
            "state schedules worst_overdue_days",
            as_of=True,
        ),
    )
