import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    ".env",
}
FORBIDDEN_SUFFIXES = (".log", ".db", ".pyc", ".swp", ".swo")
FORBIDDEN_PARTS = {"__pycache__", ".venv", "htmlcov", "node_modules"}


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return [line for line in result.stdout.splitlines() if line]


def test_no_internal_notes_or_secrets_tracked() -> None:
    offenders: list[str] = []
    for name in tracked_files():
        path = Path(name)
        if path.name in FORBIDDEN_NAMES:
            offenders.append(name)
        if name.endswith(FORBIDDEN_SUFFIXES):
            offenders.append(name)
        if FORBIDDEN_PARTS.intersection(path.parts):
            offenders.append(name)
        if path.name.startswith(".env.") and path.name != ".env.example":
            offenders.append(name)
    assert offenders == []


def test_gitignore_covers_required_patterns() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        ".env",
        "*.log",
        "__pycache__/",
        ".pytest_cache/",
        ".ruff_cache/",
        ".mypy_cache/",
        ".coverage",
        "htmlcov/",
        "dist/",
        "build/",
        "*.egg-info/",
        ".venv/",
        "node_modules/",
        ".DS_Store",
        "STATE.md",
        "TODO.md",
        "PLAN.md",
        "NOTES.md",
        "SCRATCH.md",
    ):
        assert pattern in gitignore, pattern
