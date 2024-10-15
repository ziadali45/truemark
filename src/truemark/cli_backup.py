"""Backup, verify and restore CLI commands."""

import argparse
from pathlib import Path

from truemark.backup import BackupInfo, create_backup, restore_backup, verify_backup
from truemark.cli_common import add_group, add_leaf
from truemark.render import render_fields
from truemark.store import Store


def _describe(info: BackupInfo, verb: str) -> tuple[object, str]:
    return info, f"{verb}: {info.path} (schema {info.schema_version}, {info.customers} customers)"


def _create(store: Store, args: argparse.Namespace) -> tuple[object, str]:
    info = create_backup(store, actor=args.actor, destination=Path(args.output), force=args.force)
    return _describe(info, "backup written")


def _verify(args: argparse.Namespace) -> tuple[object, str]:
    info = verify_backup(Path(args.file))
    return info, render_fields(info)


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
