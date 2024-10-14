from pathlib import Path

from helpers import make_customer
from truemark.import_entities import import_instruments
from truemark.instruments import list_instruments
from truemark.store import Store


def test_import_instruments_by_customer_code(tmp_path: Path) -> None:
    path = tmp_path / "instruments.csv"
    path.write_text(
        "customer_code,code,description,serial,interval_months,last_calibrated_on\n"
        "ACME,CAL-1,Digital caliper,SN-1,12,2026-01-31\n"
        "GHOST,CAL-2,Micrometer,SN-2,12,\n"
        "ACME,CAL-3,Thermometer,SN-3,zero,\n"
        "ACME,CAL-1,Duplicate code,SN-4,6,\n",
        encoding="utf-8",
    )
    with Store.open(":memory:") as store:
        make_customer(store)
        report = import_instruments(store, actor="alice", path=path)
        instruments = list_instruments(store)
        assert [i.code for i in instruments] == ["CAL-1"]
        assert instruments[0].next_due_on is not None
        assert instruments[0].next_due_on.isoformat() == "2027-01-31"
    assert report.created == ("ACME/CAL-1",)
    assert [error.row for error in report.errors] == [2, 3, 4]
    assert report.errors[0].code == "not_found"
    assert "interval_months" in report.errors[1].message
    assert report.errors[2].code == "conflict"
