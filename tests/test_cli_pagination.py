from pathlib import Path

import pytest

from helpers import captured_json, create_customer_cli, run_cli


def test_customer_list_pagination(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(db, "init") == 0
    capsys.readouterr()
    for index in range(3):
        assert create_customer_cli(db, code=f"C{index}", name=f"Customer {index}") == 0
    capsys.readouterr()
    assert run_cli(db, "customer", "list", "--limit", "2", "--json") == 0
    assert [row["code"] for row in captured_json(capsys)] == ["C0", "C1"]
    assert run_cli(db, "customer", "list", "--limit", "2", "--offset", "2", "--json") == 0
    assert [row["code"] for row in captured_json(capsys)] == ["C2"]
    assert run_cli(db, "customer", "list", "--limit", "0", "--json") == 2
    assert captured_json(capsys)["error"] == "validation_error"
