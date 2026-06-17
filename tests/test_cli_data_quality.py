"""Data-quality CLI leaves through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json, create_job_cli, run_command

CREATE = (
    "data-quality rule-create --actor alice --code DQ-STALE --entity job"
    " --check stale_open --severity high --threshold 30 --on 2027-01-05"
)


def test_rule_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    catalog = cli_json(lab_db, capsys, "data-quality", "catalog")
    assert len(catalog) == 16
    assert catalog[0]["entity_kind"] == "customer"
    created = command_json(lab_db, capsys, CREATE)
    assert created["code"] == "DQ-STALE" and created["threshold_days"] == 30
    shown = cli_json(lab_db, capsys, "data-quality", "rule-show", "1")
    assert shown["severity"] == "high" and shown["active"] is True
    rules = cli_json(lab_db, capsys, "data-quality", "rules", "--entity", "job")
    assert [row["code"] for row in rules] == ["DQ-STALE"]
    assert cli_json(lab_db, capsys, "data-quality", "rules", "--entity", "invoice") == []
    retuned = command_json(
        lab_db, capsys, "data-quality rule-retune 1 --actor alice --threshold 14"
    )
    assert retuned["threshold_days"] == 14
    off = command_json(lab_db, capsys, "data-quality rule-deactivate 1 --actor alice")
    assert off["active"] is False
    assert cli_json(lab_db, capsys, "data-quality", "rules", "--active-only") == []
    on = command_json(lab_db, capsys, "data-quality rule-activate 1 --actor alice")
    assert on["active"] is True


def test_preview_and_bad_rule_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_job_cli(lab_db)
    capsys.readouterr()
    command_json(lab_db, capsys, CREATE)
    preview = cli_json(lab_db, capsys, "data-quality", "preview", "1", "--as-of", "2027-02-01")
    assert [(row["entity_code"], row["age_days"]) for row in preview] == [("JOB-1", 62)]
    code, _out = run_command(
        lab_db,
        capsys,
        "data-quality rule-create --actor alice --code DQ-BAD --entity job --check nope",
    )
    assert code == 2
    code, _out = run_command(lab_db, capsys, "data-quality rule-show 999")
    assert code == 2


def test_evaluate_and_work_findings_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_job_cli(lab_db)
    capsys.readouterr()
    command_json(lab_db, capsys, CREATE)
    run = command_json(lab_db, capsys, "data-quality evaluate --actor alice --on 2027-02-01")
    assert run["findings_count"] == 1 and run["rules_evaluated"] == 1
    runs = cli_json(lab_db, capsys, "data-quality", "runs")
    assert [row["id"] for row in runs] == [1]
    shown = cli_json(lab_db, capsys, "data-quality", "run-show", "1")
    assert shown["as_of"] == "2027-02-01"
    summary = cli_json(lab_db, capsys, "data-quality", "summary")
    assert summary["open_count"] == 1 and summary["high_open"] == 1
    rows = cli_json(lab_db, capsys, "data-quality", "findings", "1")
    assert rows[0]["entity_code"] == "JOB-1" and rows[0]["status"] == "open"
    finding = cli_json(lab_db, capsys, "data-quality", "finding-show", "1")
    assert finding["severity"] == "high"
    claimed = command_json(
        lab_db,
        capsys,
        "data-quality acknowledge 1 --actor alice --on 2027-02-02 --note chasing",
    )
    assert claimed["status"] == "acknowledged"
    done = command_json(
        lab_db,
        capsys,
        "data-quality resolve 1 --actor alice --on 2027-02-03 --note completed",
    )
    assert done["status"] == "resolved"
    assert cli_json(lab_db, capsys, "data-quality", "summary")["resolution_pct"] == 100.0


def test_suppression_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_job_cli(lab_db)
    capsys.readouterr()
    command_json(lab_db, capsys, CREATE)
    suppression = command_json(
        lab_db,
        capsys,
        "data-quality suppress --actor alice --rule 1 --entity 1 --code JOB-1"
        " --reason parts-on-order --on 2027-01-21 --until 2027-03-31",
    )
    assert suppression["until_on"] == "2027-03-31" and suppression["lifted_on"] is None
    listed = cli_json(lab_db, capsys, "data-quality", "suppressions", "--rule", "1")
    assert [row["entity_code"] for row in listed] == ["JOB-1"]
    active = cli_json(
        lab_db, capsys, "data-quality", "suppressions", "--active-as-of", "2027-02-01"
    )
    assert [row["id"] for row in active] == [1]
    run = command_json(lab_db, capsys, "data-quality evaluate --actor alice --on 2027-02-01")
    assert run["findings_count"] == 0 and run["suppressed_count"] == 1
    lifted = command_json(
        lab_db, capsys, "data-quality suppression-lift 1 --actor alice --on 2027-02-10"
    )
    assert lifted["lifted_on"] == "2027-02-10"


def test_report_leaves_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_job_cli(lab_db)
    capsys.readouterr()
    command_json(lab_db, capsys, CREATE)
    command_json(lab_db, capsys, "data-quality evaluate --actor alice --on 2027-02-01")
    severity = cli_json(lab_db, capsys, "data-quality", "severity")
    assert severity[0]["key"] == "high" and severity[0]["findings"] == 1
    entities = cli_json(lab_db, capsys, "data-quality", "entities", "--run", "1")
    assert entities[0]["key"] == "job"
    effectiveness = cli_json(lab_db, capsys, "data-quality", "effectiveness")
    assert effectiveness[0]["rule_code"] == "DQ-STALE"
    trend = cli_json(lab_db, capsys, "data-quality", "trend")
    assert trend[0]["run_id"] == 1 and trend[0]["findings_delta"] is None
    waived = command_json(
        lab_db, capsys, "data-quality waive 1 --actor alice --on 2027-02-02 --note accepted"
    )
    assert waived["status"] == "waived"


def test_rule_pack_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    installed = command_json(lab_db, capsys, "data-quality rule-pack --actor alice --on 2027-01-05")
    assert installed["created"] == 11 and installed["skipped"] == 0
    again = command_json(lab_db, capsys, "data-quality rule-pack --actor alice")
    assert again["created"] == 0 and again["skipped"] == 11


def test_remediation_leaves_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_job_cli(lab_db)
    capsys.readouterr()
    command_json(lab_db, capsys, CREATE)
    command_json(lab_db, capsys, "data-quality evaluate --actor alice --on 2027-02-01")
    queue = cli_json(lab_db, capsys, "data-quality", "queue")
    assert queue[0]["rule_code"] == "DQ-STALE"
    summary = cli_json(lab_db, capsys, "data-quality", "queue-summary")
    assert summary["open_findings"] == 1
    ageing = cli_json(lab_db, capsys, "data-quality", "ageing")
    assert sum(row["findings"] for row in ageing) == 1
    claimed = command_json(
        lab_db, capsys, "data-quality bulk-acknowledge --actor alice --note triage --on 2027-02-02"
    )
    assert claimed["changed"] == 1
    resolved = command_json(
        lab_db,
        capsys,
        "data-quality bulk-resolve --actor alice --note fixed --severity high --on 2027-02-03",
    )
    assert resolved["changed"] == 1
    assert cli_json(lab_db, capsys, "data-quality", "recurring") == []
    outlook = cli_json(
        lab_db, capsys, "data-quality", "suppression-outlook", "--as-of", "2027-02-03"
    )
    assert outlook == []
    by_rule = cli_json(
        lab_db, capsys, "data-quality", "suppressions-by-rule", "--as-of", "2027-02-03"
    )
    assert by_rule == []
    tuning = cli_json(lab_db, capsys, "data-quality", "rule-tuning", "--as-of", "2027-02-03")
    assert tuning and tuning[0]["advice"] in ("keep", "retune", "escalate", "review")
    sla = cli_json(lab_db, capsys, "data-quality", "remediation-sla", "--as-of", "2027-02-03")
    assert len(sla) == 4
    offenders = cli_json(lab_db, capsys, "data-quality", "entity-offenders")
    assert isinstance(offenders, list)
    trend = cli_json(lab_db, capsys, "data-quality", "run-trend")
    assert isinstance(trend, list)
