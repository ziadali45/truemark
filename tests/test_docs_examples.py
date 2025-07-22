import re
import shlex
from pathlib import Path

import pytest

from truemark.cli import build_parser, main

ROOT = Path(__file__).resolve().parents[1]


def readme_commands() -> list[list[str]]:
    commands: list[list[str]] = []
    in_block = False
    in_quick_start = False
    for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            in_quick_start = line.strip() == "## Quick start"
            continue
        if in_quick_start and line.startswith("```sh"):
            in_block = True
            continue
        if in_block and line.startswith("```"):
            break
        if in_block and line.startswith("python -m truemark"):
            commands.append(shlex.split(line)[3:])
    return commands


def test_readme_quick_start_commands_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = readme_commands()
    assert len(commands) == 3
    for argv in commands:
        argv = [str(tmp_path / "lab.db") if arg == "lab.db" else arg for arg in argv]
        assert main(argv) == 0, argv
    output = capsys.readouterr().out
    assert "ACME" in output


def _command_groups() -> set[str]:
    parser = build_parser()
    groups: set[str] = set()
    for action in parser._actions:
        choices = getattr(action, "choices", None)
        if isinstance(choices, dict):
            groups.update(choices)
    return groups


def test_readme_mentions_every_command_group() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = sorted(group for group in _command_groups() if group not in readme)
    assert missing == [], f"README missing command groups: {missing}"


def test_readme_guide_links_exist() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"docs/[a-z-]+\.md", readme))
    assert linked
    for guide in sorted(linked):
        assert (ROOT / guide).exists(), f"README links missing guide {guide}"


def test_runbook_commands_exist_in_reference() -> None:
    runbook = (ROOT / "docs" / "runbook.md").read_text(encoding="utf-8")
    reference = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    mentioned = {
        name
        for name in re.findall(r"`([a-z-]+ [a-z-]+)`", runbook)
        if not name.startswith("truemark ") and "--" not in name
    }
    known = set(re.findall(r"`truemark ([a-z-]+ [a-z-]+)`", reference))
    unknown = sorted(name for name in mentioned if name not in known)
    assert unknown == [], f"runbook mentions unknown commands: {unknown}"
