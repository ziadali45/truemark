"""Planning guide covers forecasting, roster, pricing and quality groups."""

from pathlib import Path

from test_cli_surface import leaf_commands
from truemark.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]


def _guide() -> str:
    return (ROOT / "docs" / "planning.md").read_text(encoding="utf-8")


def _leaves(prefix: str) -> list[str]:
    return [leaf for leaf in leaf_commands(build_parser()) if leaf.startswith(prefix)]


def _assert_group_covered(prefix: str, expected: int) -> None:
    text = _guide()
    leaves = _leaves(prefix)
    assert len(leaves) == expected, leaves
    for leaf in leaves:
        assert leaf in text, leaf


def test_planning_guide_covers_forecast_commands() -> None:
    _assert_group_covered("forecast ", 17)
    text = _guide()
    assert "complete calendar months" in text
    assert "linear trend" in text
    assert "Only complete periods are scored" in text
    assert "systematic bias" in text
    assert "low/high band" in text
    assert "superseding the previous approval" in text


def test_planning_guide_covers_roster_commands() -> None:
    _assert_group_covered("roster ", 8)
    text = _guide()
    assert "Availability is derived, never stored" in text
    assert "cannot be approved by its requester" in text
    assert "Overlapping requested or approved leave" in text
    assert "prorated over available days" in text


def test_planning_guide_covers_price_list_commands() -> None:
    _assert_group_covered("price-list ", 9)
    text = _guide()
    assert "Activating retires any other active" in text
    assert "at most one" in text
    assert "Quotations keep snapshotted prices" in text
    assert "falls back to" in text
    assert "Only draft lists can be priced" in text
    assert "empty list" in text


def test_planning_guide_covers_scope_commands() -> None:
    _assert_group_covered("scope ", 23)
    text = _guide()
    assert "calibration" in text
    assert "at\nleast the CMC" in text or "least the CMC" in text
    assert "Overlapping active scopes" in text
    assert "suspended assessment" in text


def test_planning_guide_covers_asset_commands() -> None:
    _assert_group_covered("asset ", 20)
    text = _guide()
    assert "straight-line depreciation floored at salvage value" in text
    assert "disposal is refused while an asset is in maintenance" in text
    assert "disposed of terminally" in text


def test_planning_guide_covers_interval_commands() -> None:
    _assert_group_covered("interval ", 4)
    text = _guide()
    assert "frozen into a review" in text
    assert "transactionally" in text
    assert "stale review" in text


def test_planning_guide_covers_complaint_commands() -> None:
    _assert_group_covered("complaint ", 17)
    text = _guide()
    assert "critical two" in text
    assert "Closing requires corrective" in text
    assert "every transition writes an event and an audit entry" in text


def test_planning_guide_covers_metrics_commands() -> None:
    _assert_group_covered("metrics ", 3)
    text = _guide()
    assert "Prometheus text rendering" in text
    assert "sensitive fields redacted" in text
    assert "freelist" in text


def test_planning_guide_is_linked_and_substantial() -> None:
    commands = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "`docs/planning.md`" in commands
    assert "`docs/planning.md`" in readme
    assert len(_guide().splitlines()) >= 120
    headings = [line for line in _guide().splitlines() if line.startswith("## ")]
    assert headings == [
        "## Demand forecasting",
        "## Roster, holidays and leave",
        "## Versioned price lists",
        "## Accreditation scope and CMC",
        "## Equipment assets",
        "## Interval reviews",
        "## Complaints",
        "## Metrics and health",
    ]


def test_runbook_covers_planning_cadence() -> None:
    runbook = (ROOT / "docs" / "runbook.md").read_text(encoding="utf-8")
    for command in (
        "forecast generate",
        "forecast approve",
        "forecast accuracy",
        "roster holiday",
        "roster leave-decide",
        "roster available",
        "roster minutes",
        "price-list create",
        "price-list set-price",
        "price-list changes",
        "price-list activate",
        "complaint ageing",
        "scope assessments",
        "interval list",
        "subcontract standing",
        "subcontract evaluations-due",
        "retention archive-assess",
        "retention archive-approve",
        "retention holds",
        "metrics prometheus",
    ):
        assert command in runbook, command
    assert "snapshotted prices" in runbook
    assert "legal holds" in runbook
    assert "nothing is deleted" in runbook
    assert "sensitive fields redacted" in runbook
