"""Certificate reissue CLI commands."""

from pathlib import Path

import pytest

from helpers import cli_json, run_cli, seeded_cli

STEPS = [
    "job create --actor alice --code JOB-1 --instrument 1"
    " --received-on 2026-12-01 --technician 1 --standard 1",
    "measurement add --actor alice --job 1 --label P1 --nominal 10"
    " --unit mm --tolerance-plus 0.5 --tolerance-minus 0.5 --uncertainty 0.1",
    "measurement record 1 --actor alice --phase as_found --value 10.9",
    "measurement record 1 --actor alice --phase as_left --value 10.1",
    "job transition 1 --actor alice --to scheduled",
    "job transition 1 --actor alice --to in_progress",
    "job transition 1 --actor alice --to awaiting_review",
    "job transition 1 --actor alice --to completed --on 2026-12-10",
    "certificate issue --actor alice --job 1 --number CERT-1 --issued-on 2026-12-11",
]


def test_reissue_lineage_and_circulation_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    for step in STEPS:
        assert run_cli(db, *step.split()) == 0, step
    capsys.readouterr()
    code_cmd = "certificate verification-code 1 --actor alice --on 2026-12-11"
    code = cli_json(db, capsys, *code_cmd.split())
    reissue_cmd = (
        "certificate reissue 1 --actor alice --number CERT-1R"
        " --issued-on 2026-12-15 --kind lost --reason"
    )
    reissued = cli_json(db, capsys, *reissue_cmd.split(), "lost printout")
    assert reissued["reissue_kind"] == "lost"
    assert reissued["supersedes_id"] == 1
    lineage = cli_json(db, capsys, "certificate", "lineage", "1")
    assert [entry["number"] for entry in lineage] == ["CERT-1", "CERT-1R"]
    verify_cmd = f"certificate verify --code {code['code']} --as-of 2026-12-20"
    verified = cli_json(db, capsys, *verify_cmd.split())
    assert verified["outcome"] == "superseded"
    assert verified["current_certificate_number"] == "CERT-1R"
    circulation = cli_json(db, capsys, "certificate", "circulation")
    assert len(circulation) == 1
    assert circulation[0]["current_number"] == "CERT-1R"
