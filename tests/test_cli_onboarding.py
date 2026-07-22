"""Onboarding CLI leaves through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_json, command_json, run_command
from test_onboarding import REQUIRED

START = (
    "onboarding start --actor alice --customer 1 --code ONB-CLI --owner sam"
    " --started-on 2027-01-05 --target-on 2027-02-01"
)


def _complete(lab_db: Path, capsys: pytest.CaptureFixture[str], key: str) -> None:
    command_json(
        lab_db,
        capsys,
        f"onboarding complete 1 --actor alice --on 2027-01-20"
        f" --step-key {key} --note evidence-{key}",
    )


def test_onboarding_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    started = command_json(lab_db, capsys, START)
    assert started["status"] == "in_progress" and started["customer_id"] == 1
    steps = cli_json(lab_db, capsys, "onboarding", "steps", "1")
    assert steps[0]["step_key"] == "intake-details"
    early, _out = run_command(
        lab_db,
        capsys,
        "onboarding complete 1 --actor alice --on 2027-01-20"
        " --step-key contract-signed --note signed",
    )
    assert early == 1
    for key in REQUIRED:
        _complete(lab_db, capsys, key)
    progress = cli_json(lab_db, capsys, "onboarding", "progress", "1")
    assert progress["score_pct"] == 100 and progress["next_step"] == "portal-access"
    waived = command_json(
        lab_db,
        capsys,
        "onboarding waive 1 --actor alice --on 2027-01-25"
        " --step-key portal-access --reason purchase-orders",
    )
    assert waived["status"] == "waived"
    finished = command_json(
        lab_db, capsys, "onboarding finish 1 --actor alice --on 2027-01-28 --note ready"
    )
    assert finished["status"] == "active"
    shown = cli_json(lab_db, capsys, "onboarding", "show", "1")
    assert shown["code"] == "ONB-CLI"
    listed = cli_json(lab_db, capsys, "onboarding", "list", "--status", "active")
    assert [row["code"] for row in listed] == ["ONB-CLI"]


def test_onboarding_register_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command_json(lab_db, capsys, START)
    overdue = cli_json(lab_db, capsys, "onboarding", "overdue", "--as-of", "2027-02-11")
    assert overdue[0]["code"] == "ONB-CLI" and overdue[0]["days_overdue"] == 10
    summary = cli_json(lab_db, capsys, "onboarding", "summary", "--as-of", "2027-02-11")
    assert summary["in_progress"] == 1 and summary["overdue"] == 1
    history = cli_json(lab_db, capsys, "onboarding", "history", "--customer", "1")
    assert [row["code"] for row in history] == ["ONB-CLI"]
    abandoned = command_json(
        lab_db, capsys, "onboarding abandon 1 --actor alice --on 2027-02-12 --note credit-failed"
    )
    assert abandoned["status"] == "abandoned"
    assert cli_json(lab_db, capsys, "onboarding", "overdue", "--as-of", "2027-02-20") == []


def test_onboarding_analytics_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command_json(lab_db, capsys, START)
    funnel = cli_json(lab_db, capsys, "onboarding", "funnel")
    assert funnel[0]["reached"] == 1 and funnel[0]["completion_pct"] == 0.0
    owners = cli_json(lab_db, capsys, "onboarding", "owners", "--as-of", "2027-02-11")
    assert owners[0]["owner"] == "sam" and owners[0]["overdue"] == 1
    stalled = cli_json(lab_db, capsys, "onboarding", "stalled", "--as-of", "2027-02-11")
    assert stalled[0]["code"] == "ONB-CLI"
    cohorts = cli_json(lab_db, capsys, "onboarding", "cohorts")
    assert cohorts[0]["cohort"] == "2027-01"
    durations = cli_json(lab_db, capsys, "onboarding", "step-durations")
    assert durations[0]["settled"] == 0
    times = cli_json(lab_db, capsys, "onboarding", "cycle-times")
    assert times["finished_tracks"] == 0
    bottleneck = cli_json(lab_db, capsys, "onboarding", "bottleneck")
    assert bottleneck["step_key"] == "intake-details"
    forecast = cli_json(lab_db, capsys, "onboarding", "forecast", "--as-of", "2027-01-20")
    assert forecast["in_progress"] == 1
    owners = cli_json(lab_db, capsys, "onboarding", "owner-forecast", "--as-of", "2027-01-20")
    assert owners[0]["live_tracks"] == 1
    quality = cli_json(lab_db, capsys, "onboarding", "cohort-quality")
    assert quality[0]["started"] == 1
    waivers = cli_json(lab_db, capsys, "onboarding", "waivers")
    assert waivers and waivers[0]["verdict"]
    assert cli_json(lab_db, capsys, "onboarding", "owner-honesty") == []
