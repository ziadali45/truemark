"""CLI equipment history analytics leaves."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json, issue_certificate_cli, quiet
from test_cli_certificates import complete_job


def test_history_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    quiet(capsys, complete_job(lab_db))
    assert quiet(capsys, issue_certificate_cli(lab_db)) == 0
    stats = cli_json(lab_db, capsys, "instrument", "history-stats", "1", "--as-of", "2027-01-15")
    assert stats["certificates"] == 1 and stats["pass_rate_pct"] == 100
    fleet = cli_json(lab_db, capsys, "instrument", "history-fleet", "--as-of", "2027-01-15")
    assert fleet["instruments_active"] == 1 and fleet["overdue"] == 0
    results = cli_json(
        lab_db,
        capsys,
        "instrument",
        "history-results",
        "--from",
        "2026-12-01",
        "--to",
        "2026-12-31",
    )
    assert results["certificates"] == 1 and results["passed"] == 1
    risk = command_json(lab_db, capsys, "instrument history-risk --as-of 2028-06-01")
    assert [row["code"] for row in risk] == ["CAL-1"]
    gaps = command_json(lab_db, capsys, "instrument history-gaps")
    assert gaps == []
    types = command_json(lab_db, capsys, "instrument history-types --as-of 2027-01-15")
    assert types[0]["instrument_type"] == "caliper"
