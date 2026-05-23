import truemark


def test_version_is_semver_shaped() -> None:
    parts = truemark.__version__.split(".")
    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)
    assert truemark.__version__ == "0.10.0"
