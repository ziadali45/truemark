"""CLI flows for recall cases, PT analytics and depreciation."""

from pathlib import Path

import pytest

from helpers import ACTOR, command_json, make_completed_job, run_cli, run_command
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
    case = command_json(
        db,
        capsys,
        "standard recall-open 1 --actor alice --code RECALL-1 --on 2026-12-21 --due-on 2027-01-20",
    )
    assert case["status"] == "open"
    parties = command_json(db, capsys, "standard recall-parties 1")
    assert [p["certificate_number"] for p in parties] == ["CERT-1"]
    party_id = parties[0]["id"]
    early_close = "standard recall-close 1 --actor alice --on 2026-12-22 --resolution early"
    assert run_command(db, capsys, early_close)[0] == 1
    notified = command_json(
        db,
        capsys,
        f"standard recall-notify {party_id} --actor alice --on 2026-12-22 --channel email",
    )
    assert notified["channel"] == "email"
    acked = command_json(
        db, capsys, f"standard recall-ack {party_id} --actor alice --on 2026-12-23 --by qa@acme"
    )
    assert acked["acknowledged_by"] == "qa@acme"
    returned = command_json(
        db,
        capsys,
        f"standard recall-return {party_id} --actor alice --on 2026-12-27 --status returned",
    )
    assert returned["return_status"] == "returned"
    done = command_json(
        db,
        capsys,
        f"standard recall-return {party_id} --actor alice --on 2027-01-05 --status recalibrated",
    )
    assert done["return_status"] == "recalibrated"
    progress = command_json(db, capsys, "standard recall-progress 1")
    assert progress["resolved"] == 1 and progress["outstanding"] == 0
    overdue = command_json(db, capsys, "standard recall-overdue --as-of 2027-02-01")
    assert overdue[0]["days_overdue"] == 12
    closed = command_json(
        db,
        capsys,
        "standard recall-close 1 --actor alice --on 2027-01-10 --resolution Recalibrated",
    )
    assert closed["status"] == "closed"
    shown = command_json(db, capsys, "standard recall-show 1")
    assert shown["code"] == "RECALL-1"
    listed = command_json(db, capsys, "standard recall-list --status closed")
    assert [item["code"] for item in listed] == ["RECALL-1"]


def test_pt_analytics_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for index, value in enumerate(("101", "101.5", "102"), start=1):
        command_json(
            lab_db,
            capsys,
            f"pt create --actor alice --code PT-{index} --title Mass --measurand mass"
            " --unit g --assigned-value 100 --assigned-uncertainty 0.1"
            " --sigma-pt 1 --provider ProvA",
        )
        command_json(lab_db, capsys, f"pt open {index} --actor alice --on 2026-0{index}-10")
        command_json(
            lab_db,
            capsys,
            f"pt record --actor alice --round {index} --participant OWN --value {value}"
            f" --uncertainty 0.1 --reported-on 2026-0{index}-10 --own-lab",
        )
    trend = command_json(lab_db, capsys, "pt trend --measurand mass")
    assert [float(entry["z_score"]) for entry in trend] == [1.0, 1.5, 2.0]
    bias = command_json(lab_db, capsys, "pt bias")
    assert bias[0]["biased"] is True and bias[0]["rounds"] == 3
    providers = command_json(lab_db, capsys, "pt provider-performance")
    assert providers[0]["group"] == "ProvA" and providers[0]["rounds"] == 3
    parameters = command_json(lab_db, capsys, "pt parameter-performance")
    assert parameters[0]["measurand"] == "mass"


def test_asset_depreciation_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    asset = command_json(
        lab_db,
        capsys,
        "asset acquire --actor alice --code AST-1 --name Balance --category mass"
        " --cost 1200.00 --life-months 10 --on 2026-01-15 --salvage 200.00",
    )
    assert asset["cost_cents"] == 120000
    assert run_command(lab_db, capsys, "asset depreciation-policy 1")[0] == 1
    policy = command_json(
        lab_db,
        capsys,
        "asset depreciation-set 1 --actor alice --on 2026-01-15"
        " --method declining_balance --rate-bps 6000",
    )
    assert policy["method"] == "declining_balance"
    shown = command_json(lab_db, capsys, "asset depreciation-policy 1")
    assert shown["annual_rate_bps"] == 6000
    schedule = command_json(lab_db, capsys, "asset depreciation-schedule 1")
    assert len(schedule) == 10 and schedule[0]["charge_cents"] == 5000
    assert schedule[-1]["closing_cents"] == 20000
    values = command_json(lab_db, capsys, "asset book-values --as-of 2026-03-15")
    assert values[0]["book_value_cents"] == 110250
    command_json(
        lab_db,
        capsys,
        "asset dispose 1 --actor alice --on 2026-03-15 --method sold --proceeds 1150.00",
    )
    write_off = command_json(lab_db, capsys, "asset write-off 1")
    assert write_off["gain_loss_cents"] == 4750
    assert command_json(lab_db, capsys, "asset book-values --as-of 2026-03-15") == []
    included = command_json(
        lab_db, capsys, "asset book-values --as-of 2026-03-15 --include-disposed"
    )
    assert [row["asset_code"] for row in included] == ["AST-1"]
