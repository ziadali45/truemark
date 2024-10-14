from pathlib import Path

import pytest

from truemark.customers import create_customer, list_customers
from truemark.errors import ValidationError
from truemark.importing import check_fields, int_field, read_rows, run_import, text_field
from truemark.store import Store


def write(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def test_read_csv_and_json_rows(tmp_path: Path) -> None:
    csv_path = write(tmp_path, "a.csv", "code,name\nACME,Acme\n\nBETA,Beta\n")
    assert read_rows(csv_path) == [
        {"code": "ACME", "name": "Acme"},
        {"code": "BETA", "name": "Beta"},
    ]
    json_path = write(tmp_path, "a.json", '[{"code": "ACME", "name": "Acme"}]')
    assert read_rows(json_path)[0]["code"] == "ACME"
    assert read_rows(write(tmp_path, "a.txt", "code\nACME\n"), "csv")[0]["code"] == "ACME"


@pytest.mark.parametrize(
    "name,content",
    [
        ("bad.json", "{not json"),
        ("obj.json", '{"code": "ACME"}'),
        ("rows.json", "[1, 2]"),
        ("empty.json", "[]"),
        ("empty.csv", "code,name\n"),
        ("dup.csv", "code,code\nA,B\n"),
        ("ragged.csv", "code,name\nACME\n"),
        ("noext", "code\nACME\n"),
    ],
)
def test_unusable_files_refused(tmp_path: Path, name: str, content: str) -> None:
    with pytest.raises(ValidationError):
        read_rows(write(tmp_path, name, content))


def test_missing_file_and_bad_format_refused(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="cannot read"):
        read_rows(tmp_path / "nope.csv")
    path = write(tmp_path, "a.csv", "code\nACME\n")
    with pytest.raises(ValidationError, match="format must be"):
        read_rows(path, "yaml")


def test_field_helpers_are_strict() -> None:
    check_fields({"code": "A"}, required=("code",), optional=("email",))
    with pytest.raises(ValidationError, match="unknown field"):
        check_fields({"code": "A", "emial": "x"}, required=("code",))
    with pytest.raises(ValidationError, match="missing field"):
        check_fields({}, required=("code",))
    assert text_field({"name": " Acme "}, "name") == "Acme"
    assert text_field({}, "email") == ""
    with pytest.raises(ValidationError, match="must be text"):
        text_field({"name": 3}, "name")
    assert int_field({"n": "12"}, "n") == 12
    assert int_field({"n": 7}, "n") == 7
    for bad in (True, 1.5, "1.5", None):
        with pytest.raises(ValidationError, match="must be an integer"):
            int_field({"n": bad}, "n")


def test_run_import_keeps_good_rows_and_reports_bad() -> None:
    rows: list[dict[str, object]] = [
        {"code": "ACME", "name": "Acme"},
        {"code": "ACME", "name": "Duplicate"},
        {"code": "bad code!", "name": "Nope"},
        {"code": "BETA", "name": "Beta"},
    ]
    with Store.open(":memory:") as store:
        report = run_import(
            store,
            actor="alice",
            entity="customers",
            rows=rows,
            create_one=lambda row: (
                create_customer(
                    store, actor="alice", code=str(row["code"]), name=str(row["name"])
                ).code
            ),
        )
        assert [c.code for c in list_customers(store)] == ["ACME", "BETA"]
        audit = store.list_audit(entity_type="customer")
        assert len(audit) == 2  # refused rows left no audit trace
    assert report.total == 4
    assert report.imported == 2
    assert report.failed == 2
    assert report.created == ("ACME", "BETA")
    assert [error.row for error in report.errors] == [2, 3]
    assert report.errors[0].code == "conflict"
