"""Portal export packs v2: manifest, incremental, verification."""

import copy
import json
from pathlib import Path

import pytest

from helpers import ACTOR, cli_json, make_customer, make_instrument, run_cli, seeded_cli
from truemark.errors import NotFoundError, ValidationError
from truemark.portal_pack import (
    build_pack_v2,
    export_pack,
    list_exports,
    verify_export,
    verify_pack,
)
from truemark.store import Store


def test_full_pack_manifest_and_verification(store: Store) -> None:
    customer = make_customer(store)
    make_instrument(store, customer.id)
    pack = build_pack_v2(store, customer_id=customer.id, as_of="2026-12-20")
    manifest = pack["manifest"]
    assert manifest["format_version"] == 2
    assert manifest["scope"] == "full"
    assert manifest["since_on"] is None
    assert manifest["generated_on"] == "2026-12-20"
    assert manifest["customer_code"] == customer.code
    assert manifest["sections"]["instruments"]["count"] == 1
    assert len(manifest["sections"]["instruments"]["sha256"]) == 64
    result = verify_pack(pack)
    assert result.valid
    assert result.mismatches == ""
    assert list_exports(store) == []


def test_tampered_pack_fails_verification(store: Store) -> None:
    customer = make_customer(store)
    make_instrument(store, customer.id)
    pack = build_pack_v2(store, customer_id=customer.id, as_of="2026-12-20")
    tampered = copy.deepcopy(pack)
    tampered["sections"]["instruments"][0]["code"] = "FORGED"
    result = verify_pack(tampered)
    assert not result.valid
    assert "instruments:checksum" in result.mismatches
    shrunk = copy.deepcopy(pack)
    shrunk["sections"]["instruments"] = []
    assert "instruments:count" in verify_pack(shrunk).mismatches
    with pytest.raises(ValidationError):
        verify_pack({"sections": {}})


def test_incremental_pack_since_last_export(store: Store) -> None:
    customer = make_customer(store)
    make_instrument(store, customer.id, code="CAL-OLD")
    first = export_pack(store, actor=ACTOR, customer_id=customer.id, as_of="2026-12-01")
    assert first["export_id"] == 1
    assert verify_export(store, 1).valid
    incremental = export_pack(
        store,
        actor=ACTOR,
        customer_id=customer.id,
        as_of="2026-12-20",
        scope="incremental",
    )
    manifest = incremental["manifest"]
    assert manifest["scope"] == "incremental"
    assert manifest["since_on"] == "2026-12-01"
    # Nothing changed and the instrument is not due soon, so the
    # incremental pack is honestly empty rather than a full copy.
    assert incremental["sections"]["instruments"] == []
    assert manifest["sections"]["instruments"]["count"] == 0
    assert verify_pack(incremental).valid
    exports = list_exports(store, customer_id=customer.id)
    assert [entry.scope for entry in exports] == ["incremental", "full"]
    assert exports[0].item_count == 0
    assert exports[1].item_count == 1
    with pytest.raises(NotFoundError):
        verify_export(store, 999)
    with pytest.raises(ValidationError):
        build_pack_v2(store, customer_id=customer.id, as_of="2027-02-15", scope="partial")


def test_portal_pack_cli_round_trip(
    db: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    seeded_cli(db, capsys)
    pack = cli_json(
        db,
        capsys,
        "portal",
        "export",
        "--actor",
        "alice",
        "--customer",
        "1",
        "--as-of",
        "2026-12-20",
    )
    assert pack["manifest"]["format_version"] == 2
    assert pack["export_id"] == 1
    pack_file = tmp_path / "pack.json"
    pack_file.write_text(json.dumps(pack), encoding="utf-8")
    checked = cli_json(db, capsys, "portal", "verify-pack", "--file", str(pack_file))
    assert checked["valid"] is True
    stored = cli_json(db, capsys, "portal", "verify-export", "1")
    assert stored["valid"] is True
    listed = cli_json(db, capsys, "portal", "exports", "--customer", "1")
    assert len(listed) == 1
    assert listed[0]["scope"] == "full"
    assert run_cli(db, "portal", "verify-pack", "--file", str(tmp_path / "nope.json")) == 2
    capsys.readouterr()
