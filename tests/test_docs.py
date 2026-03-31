import re
import shlex
from pathlib import Path

import pytest

from test_cli_surface import leaf_commands
from truemark.cli import build_parser, main

ROOT = Path(__file__).resolve().parents[1]


def test_command_reference_matches_parser_surface() -> None:
    text = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    documented = sorted(re.findall(r"^- `truemark ([^`]+)`$", text, flags=re.MULTILINE))
    assert documented == sorted(leaf_commands(build_parser()))


def test_every_guide_linked_from_command_reference_exists() -> None:
    text = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    guides = re.findall(r"`(docs/[^`]+\.md)`", text)
    assert guides
    for guide in guides:
        assert (ROOT / guide).is_file(), guide


def test_readme_links_existing_docs() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for guide in re.findall(r"`(docs/[^`]+\.md)`", text):
        assert (ROOT / guide).is_file(), guide


def test_reporting_guide_covers_every_report_command() -> None:
    text = (ROOT / "docs" / "reporting.md").read_text(encoding="utf-8")
    leaves = leaf_commands(build_parser())
    report_leaves = [leaf for leaf in leaves if leaf.startswith("report ")]
    assert len(report_leaves) >= 10
    for leaf in report_leaves:
        assert f"report {leaf.split(' ', 1)[1]}" in text, leaf


def test_scheduling_guide_covers_every_schedule_command() -> None:
    text = (ROOT / "docs" / "scheduling.md").read_text(encoding="utf-8")
    leaves = leaf_commands(build_parser())
    schedule_leaves = [leaf for leaf in leaves if leaf.startswith("schedule ")]
    assert sorted(schedule_leaves) == [
        "schedule balance",
        "schedule escalation",
        "schedule forecast",
        "schedule move-apply-line",
        "schedule move-apply-run",
        "schedule move-expire",
        "schedule move-lines",
        "schedule move-run-record",
        "schedule move-runs",
        "schedule move-summary",
        "schedule moves",
        "schedule optimise",
        "schedule rebalance-apply",
        "schedule rebalance-apply-suggested",
        "schedule rebalance-moves",
        "schedule rebalance-suggestions",
        "schedule risk",
        "schedule standard-impact",
        "schedule unassigned",
        "schedule workload",
    ]
    for leaf in schedule_leaves:
        assert leaf in text, leaf


def test_dev_lockfile_pins_every_direct_tool() -> None:
    lock = (ROOT / "requirements-dev.lock").read_text(encoding="utf-8")
    pinned = dict(
        line.split("==", 1) for line in lock.splitlines() if line and not line.startswith("#")
    )
    for tool in ("pytest", "ruff", "mypy", "coverage"):
        assert tool in pinned
        assert pinned[tool][0].isdigit()
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "uv sync --locked --extra dev" in ci
    # CI audits the exact set uv.lock installs, exported from the
    # lock itself, rather than the hand-kept requirements-dev.lock.
    assert "uv export --locked --extra dev --no-emit-project" in ci
    assert "pip-audit -r /tmp/audit-requirements.txt" in ci
    uv_lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    for tool in ("pytest", "ruff", "mypy", "coverage"):
        assert f'name = "{tool}"' in uv_lock


def test_runbook_walkthrough_commands_all_succeed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = (ROOT / "docs" / "runbook.md").read_text(encoding="utf-8")
    walkthrough = text.split("## End-to-end job walkthrough", 1)[1].split("## Weekly", 1)[0]
    commands = [
        shlex.split(line)[1:]
        for line in walkthrough.splitlines()
        if line.startswith("truemark --db lab.db ")
    ]
    assert len(commands) >= 20
    monkeypatch.chdir(tmp_path)
    for argv in commands:
        assert main(argv) == 0, argv
    capsys.readouterr()
    assert (tmp_path / "lab-backup.db").is_file()
    assert (tmp_path / "jobs.csv").is_file()
