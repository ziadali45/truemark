"""Chained audit-trail export, signing and verification."""

import json
import stat
from pathlib import Path

import pytest

from helpers import ACTOR, make_customer, make_technician
from truemark.audit_export import (
    KEY_ENV,
    export_audit,
    get_audit_batch,
    list_audit_batches,
    verify_and_record,
    verify_audit_export,
)
from truemark.errors import ConflictError, NotFoundError, ValidationError
from truemark.store import Store


def _seeded_export(store: Store, tmp_path: Path, code: str = "EXP-1") -> Path:
    make_customer(store)
    make_technician(store)
    output = tmp_path / "audit.json"
    result = export_audit(store, actor=ACTOR, code=code, output=output)
    assert result.batch.entry_count == 2
    assert result.batch.status == "exported"
    assert result.batch.signed is False
    return output


def _rewrite(path: Path, mutate: object) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)  # type: ignore[operator]
    path.write_text(json.dumps(data), encoding="utf-8")


def test_export_chain_verifies_and_records_batch(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["format"] == "truemark.audit-export"
    assert data["seal"] == {"algorithm": "sha256-chain", "signature": None}
    assert [entry["action"] for entry in data["entries"]] == [
        "customer.create",
        "technician.create",
    ]
    assert data["entries"][1]["prev_hash"] == data["entries"][0]["hash"]
    assert data["chain_head"] == data["entries"][-1]["hash"]
    result = verify_and_record(store, actor=ACTOR, path=output)
    assert result.ok and result.signature_status == "unsigned"
    assert result.entries_checked == result.declared_count == 2
    batch = get_audit_batch(store, "EXP-1")
    assert batch.status == "verified" and batch.verified_by == ACTOR
    assert [row.code for row in list_audit_batches(store, status="verified")] == ["EXP-1"]
    with pytest.raises(NotFoundError):
        get_audit_batch(store, "NOPE-1")
    with pytest.raises(ValidationError, match="status"):
        list_audit_batches(store, status="pending")


def test_export_filters_and_empty_export(store: Store, tmp_path: Path) -> None:
    make_customer(store)
    make_technician(store)
    filtered = export_audit(
        store,
        actor=ACTOR,
        code="EXP-F",
        output=tmp_path / "filtered.json",
        action="customer.create",
    )
    assert filtered.batch.entry_count == 1
    assert json.loads(filtered.batch.filter_json) == {"action": "customer.create"}
    empty = export_audit(
        store,
        actor=ACTOR,
        code="EXP-E",
        output=tmp_path / "empty.json",
        filter_actor="nobody",
    )
    assert empty.batch.entry_count == 0
    assert empty.batch.first_entry_id is None and empty.batch.last_entry_id is None
    assert verify_audit_export(tmp_path / "empty.json").ok
    ranged = export_audit(
        store, actor=ACTOR, code="EXP-R", output=tmp_path / "ranged.json", from_id=2, to_id=2
    )
    assert ranged.batch.first_entry_id == ranged.batch.last_entry_id == 2


def test_export_refusals_leave_no_file(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    with pytest.raises(ConflictError, match="already exists"):
        export_audit(store, actor=ACTOR, code="EXP-2", output=output)
    with pytest.raises(ConflictError, match="batch code"):
        export_audit(store, actor=ACTOR, code="EXP-1", output=tmp_path / "other.json")
    assert not (tmp_path / "other.json").exists()
    with pytest.raises(ValidationError, match=KEY_ENV):
        export_audit(store, actor=ACTOR, code="EXP-3", output=tmp_path / "s.json", sign=True)
    assert not (tmp_path / "s.json").exists()
    for kwargs in ({"since": "2026-02-01", "until": "2026-01-01"}, {"from_id": 5, "to_id": 2}):
        with pytest.raises(ValidationError):
            export_audit(store, actor=ACTOR, code="EXP-4", output=tmp_path / "bad.json", **kwargs)
    assert not (tmp_path / "bad.json").exists()
