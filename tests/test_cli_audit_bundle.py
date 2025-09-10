"""CLI surface for audit export/verify and bundle transfer."""

import json
from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, drain, run_cli, seeded_cli
from truemark.bundle import bundle_checksum


def test_activity_export_verify_and_batches_cli(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seeded_cli(db, capsys)
    output = tmp_path / "audit.json"
    argv = ("activity", "export", "--actor", "alice", "--code", "EXP-CLI")
    exported = cli_json(db, capsys, *argv, "--output", str(output))
    assert exported["batch"]["code"] == "EXP-CLI"
    assert exported["batch"]["entry_count"] > 0
    verified = cli_json(db, capsys, "activity", "verify", "--file", str(output), "--actor", "alice")
    assert verified["ok"] is True
    batches = cli_json(db, capsys, "activity", "batches", "--status", "verified")
    assert [row["code"] for row in batches] == ["EXP-CLI"]
    shown = cli_json(db, capsys, "activity", "batch", "--code", "EXP-CLI")
    assert shown["status"] == "verified"
    data = json.loads(output.read_text(encoding="utf-8"))
    data["entries"][0]["detail"] = "forged"
    output.write_text(json.dumps(data), encoding="utf-8")
    assert cli_exit(db, capsys, "activity", "verify", "--file", str(output)) == 1
    broken = tmp_path / "broken.json"
    broken.write_text("{nope", encoding="utf-8")
    assert cli_exit(db, capsys, "activity", "verify", "--file", str(broken)) == 2
    assert cli_exit(db, capsys, "activity", "batch", "--code", "MISSING") == 2


def test_activity_export_sign_refused_without_key_cli(
    db: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TRUEMARK_AUDIT_SIGNING_KEY", raising=False)
    seeded_cli(db, capsys)
    argv = ("activity", "export", "--actor", "alice", "--code", "EXP-S", "--sign")
    code = cli_exit(db, capsys, *argv, "--output", str(tmp_path / "s.json"))
    assert code == 2
    assert not (tmp_path / "s.json").exists()


def test_bundle_export_import_cli_round_trip(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seeded_cli(db, capsys)
    bundle_path = tmp_path / "bundle.json"
    exported = cli_json(db, capsys, "export", "bundle", "--output", str(bundle_path))
    assert exported["counts"]["customers"] >= 1
    other = tmp_path / "other.db"
    assert run_cli(other, "init") == 0
    drain(capsys)
    imported = cli_json(
        other, capsys, "import", "bundle", "--actor", "alice", "--file", str(bundle_path)
    )
    assert imported["conflicts"] == 0 and imported["created"] > 0
    repeat = cli_json(
        other, capsys, "import", "bundle", "--actor", "alice", "--file", str(bundle_path)
    )
    assert repeat["created"] == 0 and repeat["skipped"] == imported["created"]


def test_bundle_import_conflict_exits_one_cli(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seeded_cli(db, capsys)
    bundle_path = tmp_path / "bundle.json"
    cli_json(db, capsys, "export", "bundle", "--output", str(bundle_path))
    data = json.loads(bundle_path.read_text(encoding="utf-8"))
    data["entities"]["customers"][0]["name"] = "Changed Name"
    data["checksum"] = bundle_checksum(data["entities"])
    bundle_path.write_text(json.dumps(data), encoding="utf-8")
    argv = ("import", "bundle", "--actor", "alice", "--file", str(bundle_path))
    assert cli_exit(db, capsys, *argv) == 1
    data["checksum"] = "0" * 64
    bundle_path.write_text(json.dumps(data), encoding="utf-8")
    assert cli_exit(db, capsys, *argv) == 2
