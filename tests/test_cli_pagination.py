from pathlib import Path

import pytest

from helpers import cli_exit, cli_json, create_customer_cli, quiet, run_cli
from test_cli_billing import cli_json_error


def test_customer_list_pagination(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_exit(db, capsys, "init") == 0
    for index in range(3):
        assert (
            quiet(capsys, create_customer_cli(db, code=f"C{index}", name=f"Customer {index}")) == 0
        )
    first = cli_json(db, capsys, "customer", "list", "--limit", "2")
    assert [row["code"] for row in first] == ["C0", "C1"]
    second = cli_json(db, capsys, "customer", "list", "--limit", "2", "--offset", "2")
    assert [row["code"] for row in second] == ["C2"]
    assert run_cli(db, "customer", "list", "--limit", "0", "--json") == 2
    assert cli_json_error(capsys) == "validation_error"
