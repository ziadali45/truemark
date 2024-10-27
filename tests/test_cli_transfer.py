import json
from pathlib import Path

import pytest

from helpers import captured_json
from helpers import run_cli as run


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "lab.db"
    assert run(path, "init") == 0
    return path


def test_import_partial_exits_1_with_report(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "customers.csv"
    source.write_text("code,name\nACME,Acme\nACME,Duplicate\n", encoding="utf-8")
    capsys.readouterr()
    code = run(db, "import", "customers", "--actor", "alice", "--file", str(source), "--json")
    captured = capsys.readouterr()
    assert code == 1
    report = json.loads(captured.out)
    assert report["imported"] == 1
    assert report["errors"][0]["row"] == 2
    assert "partial" in captured.err


def test_import_clean_exits_0_and_export_round_trip(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "customers.json"
    source.write_text('[{"code": "ACME", "name": "Acme"}]', encoding="utf-8")
    assert run(db, "import", "customers", "--actor", "alice", "--file", str(source)) == 0
    capsys.readouterr()
    assert run(db, "export", "jobs") == 0
    assert capsys.readouterr().out.startswith("code,customer_code")
    output = tmp_path / "due.csv"
    assert run(db, "export", "due", "--output", str(output)) == 0
    assert "exported 0 due" in capsys.readouterr().out
    assert run(db, "export", "due", "--output", str(output)) == 1  # exists, no --force
    capsys.readouterr()
    assert run(db, "export", "certificates", "--format", "json", "--json") == 0
    assert captured_json(capsys) == []


def test_import_unusable_file_exits_2(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "bad.json"
    source.write_text("{nope", encoding="utf-8")
    capsys.readouterr()
    assert run(db, "import", "standards", "--actor", "alice", "--file", str(source)) == 2
    assert "not valid JSON" in capsys.readouterr().err
