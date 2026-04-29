"""Bundle v2 export/import round-trip and conflict semantics."""

import json
from pathlib import Path

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_technician
from truemark.bundle import (
    bundle_checksum,
    bundle_entities,
    export_bundle,
    import_bundle,
)
from truemark.customers import set_customer_active
from truemark.errors import ConflictError, ValidationError
from truemark.instruments import retire_instrument
from truemark.procedures import add_procedure_point, create_procedure, set_procedure_active
from truemark.specs import Customer, ReferenceStandard
from truemark.standards import retire_standard
from truemark.store import Store
from truemark.technicians import set_technician_active


def _seed(store: Store, customer: Customer, standard: ReferenceStandard) -> None:
    instrument = make_instrument(store, customer.id)
    retired = make_instrument(store, customer.id, code="OLD-1")
    retire_instrument(store, actor=ACTOR, instrument_id=retired.id)
    dormant = make_customer(store, code="DORMANT")
    make_instrument(store, dormant.id, code="D-1")
    set_customer_active(store, actor=ACTOR, customer_id=dormant.id, active=False)
    technician = make_technician(store)
    set_technician_active(store, actor=ACTOR, technician_id=technician.id, active=False)
    retire_standard(store, actor=ACTOR, standard_id=standard.id)
    procedure = create_procedure(
        store,
        actor=ACTOR,
        code="PROC-BUNDLE",
        name="Bundle caliper procedure",
        instrument_type="digital caliper",
        required_competency=2,
        price_cents=12500,
    )
    for sort_order, (label, nominal) in enumerate((("low", "10"), ("high", "100")), start=1):
        spec = {"label": label, "nominal": nominal, "unit": "mm", "sort_order": sort_order}
        spec |= {"tolerance_plus": "0.05", "tolerance_minus": "0.05", "uncertainty": "0.01"}
        add_procedure_point(store, actor=ACTOR, procedure_id=procedure.id, **spec)
    set_procedure_active(store, actor=ACTOR, procedure_id=procedure.id, active=False)
    assert instrument.code == "CAL-1"


def test_bundle_round_trip_reproduces_entity_payload(
    store: Store, tmp_path: Path, customer: Customer, standard: ReferenceStandard
) -> None:
    _seed(store, customer, standard)
    output = tmp_path / "bundle.json"
    result = export_bundle(store, output=output)
    assert result.counts == {
        "customers": 2,
        "technicians": 1,
        "standards": 1,
        "procedures": 1,
        "instruments": 3,
    }
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["format"] == "truemark.bundle" and data["version"] == 2
    assert data["checksum"] == result.checksum == bundle_checksum(data["entities"])
    with Store.open(":memory:") as fresh:
        report = import_bundle(fresh, actor=ACTOR, path=output)
        assert (report.created, report.skipped, report.conflicts) == (8, 0, 0)
        assert bundle_entities(fresh) == data["entities"]
        again = tmp_path / "bundle-again.json"
        assert export_bundle(fresh, output=again).checksum == result.checksum
        repeat = import_bundle(fresh, actor=ACTOR, path=output)
        assert (repeat.created, repeat.skipped, repeat.conflicts) == (0, 8, 0)
        assert all(item.outcome == "skipped" for item in repeat.items)


def test_bundle_export_refuses_overwrite(store: Store, tmp_path: Path) -> None:
    output = tmp_path / "bundle.json"
    export_bundle(store, output=output)
    with pytest.raises(ConflictError, match="already exists"):
        export_bundle(store, output=output)
    assert export_bundle(store, output=output, force=True).counts["customers"] == 0


def _write_bundle(path: Path, entities: dict[str, list[dict[str, object]]], **over: object) -> Path:
    payload: dict[str, object] = {
        "format": "truemark.bundle",
        "version": 2,
        "exported_at": "2026-12-25T00:00:00+00:00",
        "entities": entities,
        "checksum": bundle_checksum(entities),
    }
    payload.update(over)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _empty_entities() -> dict[str, list[dict[str, object]]]:
    names = ("customers", "technicians", "standards", "procedures", "instruments")
    return {name: [] for name in names}


def _customer(code: str, name: str = "Acme") -> dict[str, object]:
    return {"code": code, "name": name, "email": "", "address": "", "active": True}


def test_differing_existing_record_conflicts_others_land(store: Store, tmp_path: Path) -> None:
    make_customer(store)  # ACME with the helper's name
    entities = _empty_entities()
    entities["customers"] = [_customer("ACME", "Different Name"), _customer("NEWCO")]
    report = import_bundle(store, actor=ACTOR, path=_write_bundle(tmp_path / "b.json", entities))
    assert (report.created, report.skipped, report.conflicts) == (1, 0, 1)
    conflict = next(item for item in report.items if item.outcome == "conflict")
    assert conflict.code == "ACME" and "different data" in conflict.message
    codes = [row["code"] for row in bundle_entities(store)["customers"]]
    assert codes == ["ACME", "NEWCO"]


def test_unknown_record_field_is_a_conflict_not_a_drop(store: Store, tmp_path: Path) -> None:
    entities = _empty_entities()
    bad = _customer("BADCO")
    bad["surprise"] = 1
    entities["customers"] = [bad, _customer("GOODCO"), _customer("GOODCO")]
    report = import_bundle(store, actor=ACTOR, path=_write_bundle(tmp_path / "b.json", entities))
    assert (report.created, report.skipped, report.conflicts) == (1, 1, 1)
    assert "unknown field" in report.items[0].message


def test_instrument_for_unknown_customer_conflicts(store: Store, tmp_path: Path) -> None:
    entities = _empty_entities()
    ghost: dict[str, object] = {"customer_code": "GHOST", "code": "G-1", "status": "active"}
    ghost |= {"instrument_type": "caliper", "description": "Ghost caliper", "serial": "SN-G"}
    ghost |= {"manufacturer": "", "model": "", "interval_months": 12, "last_calibrated_on": None}
    entities["instruments"] = [ghost]
    report = import_bundle(store, actor=ACTOR, path=_write_bundle(tmp_path / "b.json", entities))
    assert report.conflicts == 1
    assert report.items[0].code == "GHOST/G-1"
    assert "not found" in report.items[0].message


def test_structurally_bad_bundles_refused_whole(store: Store, tmp_path: Path) -> None:
    entities = _empty_entities()
    entities["customers"] = [_customer("ACME")]
    cases = [
        ({"version": 1}, "unsupported bundle version"),
        ({"format": "other"}, "not a truemark bundle"),
        ({"checksum": "0" * 64}, "checksum mismatch"),
        ({"extra": True}, "v2 shape"),
    ]
    for over, message in cases:
        path = _write_bundle(tmp_path / "b.json", entities, **over)
        with pytest.raises(ValidationError, match=message):
            import_bundle(store, actor=ACTOR, path=path)
    unknown = _empty_entities()
    unknown["widgets"] = []
    with pytest.raises(ValidationError, match="entities must be exactly"):
        import_bundle(store, actor=ACTOR, path=_write_bundle(tmp_path / "b.json", unknown))
    broken = tmp_path / "broken.json"
    broken.write_text("[1, 2", encoding="utf-8")
    with pytest.raises(ValidationError, match="not valid JSON"):
        import_bundle(store, actor=ACTOR, path=broken)
    assert bundle_entities(store)["customers"] == []  # nothing landed


def test_bundle_record_shape_edges_are_conflicts(store: Store, tmp_path: Path) -> None:
    entities = _empty_entities()
    bad_active = _customer("BADACT")
    bad_active["active"] = "yes"
    entities["customers"] = [bad_active]
    base: dict[str, object] = {"instrument_type": "caliper", "required_competency": 1}
    base |= {"price_cents": 0, "active": True}
    entities["procedures"] = [
        {**base, "code": "P-BAD", "name": "Bad points", "points": "nope"},
        {**base, "code": "P-BAD2", "name": "Bad point", "points": [42]},
    ]
    ghost = {"customer_code": "ACME", "code": "I-1", "status": "lost"}
    ghost |= {"instrument_type": "", "description": "x", "manufacturer": "", "model": ""}
    ghost |= {"serial": "S", "interval_months": 12, "last_calibrated_on": None}
    entities["instruments"] = [ghost]
    report = import_bundle(store, actor=ACTOR, path=_write_bundle(tmp_path / "b.json", entities))
    assert report.created == 0 and report.conflicts == 4
    messages = " ".join(item.message for item in report.items)
    assert "must be true or false" in messages
    assert "points must be a list" in messages
    assert "status must be active or retired" in messages
