"""Backup, verify and restore CLI commands."""

import argparse
from pathlib import Path

from truemark import backup_audit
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
    return table_outcome(rows, ["table", "rows"])


def _compare(args: argparse.Namespace) -> tuple[object, str]:
    rows = backup_audit.compare_backups(Path(args.before), Path(args.after))
    return table_outcome(rows, ["table", "before_rows", "after_rows", "delta"])


def _drill(args: argparse.Namespace) -> tuple[object, str]:
    return fields_outcome(backup_audit.restore_drill(Path(args.file)))


def _restore(args: argparse.Namespace) -> tuple[object, str]:
    info = restore_backup(Path(args.from_file), Path(args.db), actor=args.actor, force=args.force)
    return _describe(info, "database restored")


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    backups = add_group(subparsers, "backup", "database backup")
    parser = add_leaf(backups, "create", "write a consistent backup", _create, actor=True)
    parser.add_argument("--output", required=True, help="backup file to write")
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    parser = add_leaf(backups, "verify", "verify a backup file", None, raw_handler=_verify)
    parser.add_argument("--file", required=True, help="backup file to verify")
    for name, help_text, handler in (
        ("inventory", "row counts per table in a backup", _inventory),
        ("drill", "restore a backup into scratch and verify", _drill),
    ):
        parser = add_leaf(backups, name, help_text, None, raw_handler=handler)
        parser.add_argument("--file", required=True, help="backup file")
    parser = add_leaf(backups, "compare", "diff two backups", None, raw_handler=_compare)
    parser.add_argument("--before", required=True, help="earlier backup file")
    parser.add_argument("--after", required=True, help="later backup file")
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
