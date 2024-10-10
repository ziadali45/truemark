import shlex
from pathlib import Path

import pytest

from truemark.cli import main

ROOT = Path(__file__).resolve().parents[1]


def readme_commands() -> list[list[str]]:
    commands: list[list[str]] = []
    in_block = False
    for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("```sh"):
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
