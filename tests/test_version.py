import truemark


def test_version_is_semver_shaped() -> None:
    parts = truemark.__version__.split(".")
    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)
    assert truemark.__version__ == "0.11.0"


def test_changelog_names_current_version() -> None:
    from pathlib import Path

    changelog = Path(__file__).resolve().parents[1] / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    assert f"## [{truemark.__version__}]" in text
    released = [line for line in text.splitlines() if line.startswith("## [0.")]
    assert released[0].startswith(f"## [{truemark.__version__}]")
    assert text.index("## [Unreleased]") < text.index(released[0])
    assert "Semantic Versioning" in text
    assert len(released) >= 2
