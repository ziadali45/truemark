"""CLI flows for recall cases, PT analytics and depreciation."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_exit, cli_json, make_completed_job, run_cli
from truemark.certificates import issue_certificate
from truemark.recall import record_finding
from truemark.store import Store


def test_recall_case_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_cli(db, "init")
    capsys.readouterr()
    with Store.open(db) as store:
        job = make_completed_job(store)
        issue_certificate(
            store, actor=ACTOR, job_id=job.id, number="CERT-1", issued_on="2026-12-11"
        )
        record_finding(
            store,
            actor=ACTOR,
            code="FIND-1",
            standard_id=int(job.standard_id or 0),
            found_on="2026-12-20",
            deviation="0.02",
            description="Found high",
        )
    case = cli_json(
        db,
        capsys,
        "standard",
        "recall-open",
        "1",
        "--actor",
        "alice",
        "--code",
        "RECALL-1",
        "--on",
        "2026-12-21",
        "--due-on",
        "2027-01-20",
    )
    assert case["status"] == "open"
    parties = cli_json(db, capsys, "standard", "recall-parties", "1")
    assert [p["certificate_number"] for p in parties] == ["CERT-1"]
    party_id = str(parties[0]["id"])
    assert (
        cli_exit(
            db,
            capsys,
            "standard",
            "recall-close",
            "1",
            "--actor",
            "alice",
            "--on",
            "2026-12-22",
            "--resolution",
            "early",
        )
        == 1
    )
    notified = cli_json(
        db,
        capsys,
        "standard",
        "recall-notify",
        party_id,
        "--actor",
        "alice",
        "--on",
        "2026-12-22",
        "--channel",
        "email",
    )
    assert notified["channel"] == "email"
    acked = cli_json(
        db,
        capsys,
        "standard",
        "recall-ack",
        party_id,
        "--actor",
        "alice",
        "--on",
        "2026-12-23",
        "--by",
        "qa@acme",
    )
    assert acked["acknowledged_by"] == "qa@acme"
    returned = cli_json(
        db,
        capsys,
        "standard",
        "recall-return",
        party_id,
        "--actor",
        "alice",
        "--on",
        "2026-12-27",
        "--status",
        "returned",
    )
    assert returned["return_status"] == "returned"
    done = cli_json(
        db,
        capsys,
        "standard",
        "recall-return",
        party_id,
        "--actor",
        "alice",
        "--on",
        "2027-01-05",
        "--status",
        "recalibrated",
    )
    assert done["return_status"] == "recalibrated"
    progress = cli_json(db, capsys, "standard", "recall-progress", "1")
    assert progress["resolved"] == 1 and progress["outstanding"] == 0
    assert (
        cli_json(db, capsys, "standard", "recall-overdue", "--as-of", "2027-02-01")[0][
            "days_overdue"
        ]
        == 12
    )
    closed = cli_json(
        db,
        capsys,
        "standard",
        "recall-close",
        "1",
        "--actor",
        "alice",
        "--on",
        "2027-01-10",
        "--resolution",
        "Recalibrated",
    )
    assert closed["status"] == "closed"
    shown = cli_json(db, capsys, "standard", "recall-show", "1")
    assert shown["code"] == "RECALL-1"
    listed = cli_json(db, capsys, "standard", "recall-list", "--status", "closed")
    assert [item["code"] for item in listed] == ["RECALL-1"]


def test_pt_analytics_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for index, value in enumerate(("101", "101.5", "102"), start=1):
        cli_json(
            lab_db,
            capsys,
            "pt",
            "create",
            "--actor",
            "alice",
            "--code",
            f"PT-{index}",
            "--title",
            "Mass",
            "--measurand",
            "mass",
            "--unit",
            "g",
            "--assigned-value",
            "100",
            "--assigned-uncertainty",
            "0.1",
            "--sigma-pt",
            "1",
            "--provider",
            "ProvA",
        )
        cli_json(
            lab_db,
            capsys,
            "pt",
            "open",
            str(index),
            "--actor",
            "alice",
            "--on",
            f"2026-0{index}-10",
        )
        cli_json(
            lab_db,
            capsys,
            "pt",
            "record",
            "--actor",
            "alice",
            "--round",
            str(index),
            "--participant",
            "OWN",
            "--value",
            value,
            "--uncertainty",
            "0.1",
            "--reported-on",
            f"2026-0{index}-10",
            "--own-lab",
        )
    trend = cli_json(lab_db, capsys, "pt", "trend", "--measurand", "mass")
    assert [float(entry["z_score"]) for entry in trend] == [1.0, 1.5, 2.0]
    bias = cli_json(lab_db, capsys, "pt", "bias")
    assert bias[0]["biased"] is True and bias[0]["rounds"] == 3
    providers = cli_json(lab_db, capsys, "pt", "provider-performance")
    assert providers[0]["group"] == "ProvA" and providers[0]["rounds"] == 3
    parameters = cli_json(lab_db, capsys, "pt", "parameter-performance")
    assert parameters[0]["measurand"] == "mass"


def test_asset_depreciation_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    asset = cli_json(
        lab_db,
        capsys,
        "asset",
        "acquire",
        "--actor",
        "alice",
        "--code",
        "AST-1",
        "--name",
        "Balance",
        "--category",
        "mass",
        "--cost",
        "1200.00",
        "--life-months",
        "10",
        "--on",
        "2026-01-15",
        "--salvage",
        "200.00",
    )
    assert asset["cost_cents"] == 120000
    assert cli_exit(lab_db, capsys, "asset", "depreciation-policy", "1") == 1
    policy = cli_json(
        lab_db,
        capsys,
        "asset",
        "depreciation-set",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-01-15",
        "--method",
        "declining_balance",
        "--rate-bps",
        "6000",
    )
    assert policy["method"] == "declining_balance"
    shown = cli_json(lab_db, capsys, "asset", "depreciation-policy", "1")
    assert shown["annual_rate_bps"] == 6000
    schedule = cli_json(lab_db, capsys, "asset", "depreciation-schedule", "1")
    assert len(schedule) == 10 and schedule[0]["charge_cents"] == 5000
    assert schedule[-1]["closing_cents"] == 20000
    values = cli_json(lab_db, capsys, "asset", "book-values", "--as-of", "2026-03-15")
    assert values[0]["book_value_cents"] == 110250
    cli_json(
        lab_db,
        capsys,
        "asset",
        "dispose",
        "1",
        "--actor",
        "alice",
        "--on",
        "2026-03-15",
        "--method",
        "sold",
        "--proceeds",
        "1150.00",
    )
    write_off = cli_json(lab_db, capsys, "asset", "write-off", "1")
    assert write_off["gain_loss_cents"] == 4750
    assert cli_json(lab_db, capsys, "asset", "book-values", "--as-of", "2026-03-15") == []
    included = cli_json(
        lab_db, capsys, "asset", "book-values", "--as-of", "2026-03-15", "--include-disposed"
    )
    assert [row["asset_code"] for row in included] == ["AST-1"]
