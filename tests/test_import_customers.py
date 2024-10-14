from pathlib import Path

from truemark.customers import list_customers
from truemark.import_entities import import_customers
from truemark.store import Store


def test_import_customers_csv_partial(tmp_path: Path) -> None:
    path = tmp_path / "customers.csv"
    path.write_text(
        "code,name,email\n"
        "ACME,Acme Manufacturing,lab@example.com\n"
        "BETA,Beta Works,not-an-email\n"
        "GAMMA,Gamma Ltd,\n",
        encoding="utf-8",
    )
    with Store.open(":memory:") as store:
        report = import_customers(store, actor="alice", path=path)
        assert [c.code for c in list_customers(store)] == ["ACME", "GAMMA"]
    assert report.imported == 2
    assert report.failed == 1
    assert report.errors[0].row == 2
    assert "email" in report.errors[0].message


def test_import_customers_json_unknown_field_refused_per_row(tmp_path: Path) -> None:
    path = tmp_path / "customers.json"
    path.write_text(
        '[{"code": "ACME", "name": "Acme", "discount": 5}, {"code": "BETA", "name": "Beta"}]',
        encoding="utf-8",
    )
    with Store.open(":memory:") as store:
        report = import_customers(store, actor="alice", path=path)
        assert [c.code for c in list_customers(store)] == ["BETA"]
    assert report.errors[0].row == 1
    assert "unknown field" in report.errors[0].message
    assert "discount" in report.errors[0].message
