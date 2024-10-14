import json
from pathlib import Path

from truemark.import_entities import import_standards
from truemark.standards import list_standards
from truemark.store import Store

ROW = {
    "code": "STD-1",
    "name": "Gauge block set",
    "serial": "GB-100",
    "traceability_ref": "NMI-CERT-2026-441",
    "calibrated_on": "2026-07-01",
    "expires_on": "2027-06-30",
    "uncertainty": "0.002",
    "unit": "mm",
}


def test_import_standards_json(tmp_path: Path) -> None:
    bad_dates = dict(ROW, code="STD-2", expires_on="2026-01-01")
    numeric = dict(ROW, code="STD-3", uncertainty=0.002)
    path = tmp_path / "standards.json"
    path.write_text(json.dumps([ROW, bad_dates, numeric]), encoding="utf-8")
    with Store.open(":memory:") as store:
        report = import_standards(store, actor="alice", path=path)
        assert [s.code for s in list_standards(store)] == ["STD-1"]
    assert report.imported == 1
    assert [error.row for error in report.errors] == [2, 3]
    assert "expires_on" in report.errors[0].message
    # A JSON float uncertainty is refused: exact decimals travel as text.
    assert "uncertainty must be text" in report.errors[1].message
