import json
from pathlib import Path

import pytest

from test_cli_certificates import complete_job
from test_cli_customers import run


def test_invoice_create_and_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "lab.db"
    complete_job(db)
    capsys.readouterr()
    assert (
        run(
            db,
            "invoice",
            "create",
            "--actor",
            "alice",
            "--customer",
            "1",
            "--number",
            "INV-1",
            "--jobs",
            "1",
            "--json",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_cents"] == 15000
    assert payload["total"] == "150.00"
    assert payload["status"] == "draft"
    assert run(db, "invoice", "list", "--status", "draft") == 0
    assert "INV-1" in capsys.readouterr().out
    assert run(db, "invoice", "show", "1") == 0
    assert "total: 150.00" in capsys.readouterr().out
