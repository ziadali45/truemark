"""Guides cover the branch, PT and quality-system command groups."""

import re
from pathlib import Path

from test_cli_surface import leaf_commands
from truemark.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]


def _guide(name: str) -> str:
    return (ROOT / "docs" / name).read_text(encoding="utf-8")


def _leaves(prefix: str) -> list[str]:
    return [leaf for leaf in leaf_commands(build_parser()) if leaf.startswith(prefix)]


def test_branch_guide_covers_branch_and_transfer_commands() -> None:
    text = _guide("branches.md")
    for leaf in _leaves("branch ") + _leaves("transfer "):
        assert leaf in text, leaf
    assert "UNSCOPED" in text
    assert "in transit" in text
    assert "custody transfer event" in text


def test_proficiency_guide_covers_pt_commands() -> None:
    text = _guide("proficiency.md")
    for leaf in _leaves("pt "):
        assert leaf in text, leaf
    assert "ISO 13528" in text
    assert "z-score" in text
    assert "En number" in text
    assert "median absolute" in text
    assert "sigma_pt" in text


def test_quality_guide_covers_audit_capa_document_commands() -> None:
    text = _guide("quality-system.md")
    groups = ("internal-audit ", "capa ", "document ", "complaint ", "method-validation ")
    for prefix in groups:
        for leaf in _leaves(prefix):
            assert leaf in text, leaf
    assert "open major findings cannot complete" in text
    assert "owner cannot verify their own action" in text
    assert "never by its own author" in text
    assert "next\nreview date" in text or "next review" in text


def test_quality_guide_covers_people_commands() -> None:
    text = _guide("quality-system.md")
    groups = ("certification ", "training ", "authorization ")
    for prefix in groups:
        for leaf in _leaves(prefix):
            assert leaf in text, leaf
    assert "expired,\nsuspended and revoked authorizations block" in text
    assert "nobody is authorized" in text
    assert "courses and hours per technician" in text


def test_operations_guide_covers_operations_commands() -> None:
    text = _guide("operations.md")
    groups = (
        "notification ",
        "snapshot ",
        "currency ",
        "subcontract ",
        "sla ",
        "retention ",
        "activity ",
        "portal ",
    )
    for prefix in groups:
        for leaf in _leaves(prefix):
            assert leaf in text, leaf
    assert "nothing is sent directly" in text
    assert "A missing rate is refused" in text
    assert "it never deletes" in text


def test_command_reference_links_new_guides() -> None:
    text = _guide("commands.md")
    assert "`docs/branches.md`" in text
    assert "`docs/proficiency.md`" in text
    assert "`docs/quality-system.md`" in text
    for name in ("branches.md", "proficiency.md", "quality-system.md"):
        assert (ROOT / "docs" / name).is_file()
        assert len(_guide(name).splitlines()) >= 25


def test_handbook_commands_all_exist() -> None:
    text = _guide("handbook.md")
    leaves = set(leaf_commands(build_parser()))
    named = re.findall(r"`([a-z][a-z-]* [a-z][a-z-]*)`", text)
    assert len(named) >= 20
    for command in named:
        assert command in leaves, command
    assert "60 days" in text and "three" in text
