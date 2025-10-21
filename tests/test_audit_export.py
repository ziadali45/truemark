"""Chained audit-trail export, signing and verification."""

import json
import stat
from pathlib import Path

import pytest

from helpers import ACTOR, make_customer, make_technician
from truemark.audit_chain import KEY_ENV, entry_hash, genesis
from truemark.audit_export import (
    export_audit,
    get_audit_batch,
    list_audit_batches,
    verify_and_record,
)
from truemark.audit_verify import verify_audit_export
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


def test_tampered_entry_is_first_mismatch(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    _rewrite(output, lambda data: data["entries"][0].update(detail="forged"))
    result = verify_and_record(store, actor=ACTOR, path=output)
    assert not result.ok
    assert result.first_mismatch_id == 1
    assert any("hash mismatch" in problem for problem in result.problems)
    assert get_audit_batch(store, "EXP-1").status == "failed"


def test_truncated_and_extended_exports_fail(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    original = output.read_text(encoding="utf-8")
    _rewrite(output, lambda data: data["entries"].pop())
    truncated = verify_audit_export(output)
    assert not truncated.ok
    assert any("truncated" in problem for problem in truncated.problems)
    assert any("chain head" in problem for problem in truncated.problems)
    output.write_text(original, encoding="utf-8")
    _rewrite(output, lambda data: data["entries"].append(dict(data["entries"][-1])))
    extended = verify_audit_export(output)
    assert not extended.ok
    assert any("extended" in problem for problem in extended.problems)
    assert any("not strictly increasing" in problem for problem in extended.problems)


def test_reordered_and_relinked_entries_fail(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    _rewrite(output, lambda data: data["entries"].reverse())
    result = verify_audit_export(output)
    assert not result.ok
    assert result.first_mismatch_id == 2
    assert any("prev_hash" in problem for problem in result.problems)


def test_signed_export_needs_the_key_to_verify(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_ENV, "correct horse battery staple")
    make_customer(store)
    output = tmp_path / "signed.json"
    result = export_audit(store, actor=ACTOR, code="EXP-S", output=output, sign=True)
    assert result.batch.signed is True
    verified = verify_audit_export(output, require_signature=True)
    assert verified.ok and verified.signature_status == "verified"
    monkeypatch.setenv(KEY_ENV, "wrong key")
    wrong = verify_audit_export(output)
    assert not wrong.ok and wrong.signature_status == "invalid"
    monkeypatch.delenv(KEY_ENV)
    unverifiable = verify_audit_export(output)
    assert not unverifiable.ok and unverifiable.signature_status == "unverifiable"
    assert any(KEY_ENV in problem for problem in unverifiable.problems)


def test_unsigned_export_fails_when_signature_required(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    result = verify_audit_export(output, require_signature=True)
    assert not result.ok and result.signature_status == "unsigned"


def test_corrupt_exports_raise_typed_errors(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValidationError, match="not valid JSON"):
        verify_audit_export(broken)
    with pytest.raises(ValidationError, match="cannot read"):
        verify_audit_export(tmp_path / "missing.json")
    _rewrite(output, lambda data: data.update(version=99))
    with pytest.raises(ValidationError, match="unsupported audit export version"):
        verify_audit_export(output)
    _rewrite(output, lambda data: (data.update(version=1), data.update(extra=1)))
    with pytest.raises(ValidationError, match="fields"):
        verify_audit_export(output)


def test_unknown_batch_verifies_on_file_alone(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    with Store.open(":memory:") as elsewhere:
        result = verify_and_record(elsewhere, actor=ACTOR, path=output)
        assert result.ok
        assert list_audit_batches(elsewhere) == []


def test_export_filter_validation_edges(store: Store, tmp_path: Path) -> None:
    make_customer(store)
    cases = [
        {"filter_actor": "  "},
        {"from_id": 0},
        {"since": "not-a-date"},
        {"entity_type": ""},
    ]
    for kwargs in cases:
        with pytest.raises(ValidationError):
            export_audit(store, actor=ACTOR, code="EXP-X", output=tmp_path / "x.json", **kwargs)
    window = {"since": "2000-01-01", "until": "2999-01-01", "entity_type": "customer"}
    dated = export_audit(store, actor=ACTOR, code="EXP-D", output=tmp_path / "d.json", **window)
    assert dated.batch.entry_count == 1


def test_malformed_entries_and_seals_report_problems(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    original = output.read_text(encoding="utf-8")
    mutations = [
        lambda data: data["entries"][0].update(extra=1),
        lambda data: data["entries"][0].update(id="one"),
        lambda data: data["entries"][0].update(entity_id="one"),
        lambda data: data["entries"][0].update(actor=7),
        lambda data: data.update(first_id=99),
        lambda data: data["seal"].update(signature="abc"),
        lambda data: data["seal"].update(algorithm="rot13"),
    ]
    for mutate in mutations:
        output.write_text(original, encoding="utf-8")
        _rewrite(output, mutate)
        assert not verify_audit_export(output).ok
    for payload, message in (
        ("[1]", "must be a JSON object"),
        ('{"format": "x"}', "fields"),
    ):
        broken = tmp_path / "broken.json"
        broken.write_text(payload, encoding="utf-8")
        with pytest.raises(ValidationError, match=message):
            verify_audit_export(broken)


def test_recomputed_chain_forgery_fails_against_batch(store: Store, tmp_path: Path) -> None:
    output = _seeded_export(store, tmp_path)
    data = json.loads(output.read_text(encoding="utf-8"))
    data["entries"][0]["detail"] = "forged"
    prev = genesis(data["batch_code"])
    for entry in data["entries"]:
        entry["prev_hash"] = prev
        entry["hash"] = entry_hash(prev, entry)
        prev = entry["hash"]
    data["chain_head"] = prev
    output.write_text(json.dumps(data), encoding="utf-8")
    assert verify_audit_export(output).ok  # internally consistent forgery
    result = verify_and_record(store, actor=ACTOR, path=output)
    assert not result.ok
    assert any("recorded batch" in problem for problem in result.problems)
