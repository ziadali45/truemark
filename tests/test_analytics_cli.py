"""Analytics leaves through the real CLI entry point.

Every analytics group added for the final stretch is
exercised against the seeded lab database, so a leaf that
parses but crashes on real rows cannot ship unnoticed.
Empty registers still return their verdict rows.
"""

from pathlib import Path

import pytest

from helpers import cli_json, command_json

AS_OF = ("--as-of", "2026-12-20")


def test_complaint_and_consumable_analytics_leaves(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pace = cli_json(lab_db, capsys, "complaint", "pace")
    assert {row["severity"] for row in pace} == {"minor", "major", "critical"}
    owners = cli_json(lab_db, capsys, "complaint", "owners", *AS_OF)
    assert isinstance(owners, list)
    repeats = cli_json(lab_db, capsys, "complaint", "repeats")
    assert repeats == []
    channels = cli_json(lab_db, capsys, "complaint", "channels")
    assert isinstance(channels, list)
    satisfaction = cli_json(lab_db, capsys, "complaint", "satisfaction")
    assert isinstance(satisfaction, list)
    mix = cli_json(lab_db, capsys, "consumable", "movement-mix")
    assert [row["kind"] for row in mix] == ["receive", "issue", "adjust", "expire"]
    waste = cli_json(lab_db, capsys, "consumable", "waste")
    assert isinstance(waste, list)
    dead = cli_json(lab_db, capsys, "consumable", "dead-stock", *AS_OF)
    assert isinstance(dead, list)
    drift = cli_json(lab_db, capsys, "consumable", "price-drift")
    assert isinstance(drift, list)
    job_use = cli_json(lab_db, capsys, "consumable", "job-use")
    assert isinstance(job_use, list)


def test_contract_and_document_analytics_leaves(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pipeline = cli_json(lab_db, capsys, "contract", "renewal-pipeline", *AS_OF)
    assert isinstance(pipeline, list)
    concentration = cli_json(lab_db, capsys, "contract", "concentration")
    assert isinstance(concentration, list)
    intervals = cli_json(lab_db, capsys, "contract", "interval-mix")
    assert isinstance(intervals, list)
    load = cli_json(lab_db, capsys, "contract", "due-load", *AS_OF)
    assert len(load) == 6
    assert load[0]["month"] == "2026-12"
    dormant = cli_json(lab_db, capsys, "contract", "dormant", *AS_OF)
    assert isinstance(dormant, list)
    cadence = cli_json(lab_db, capsys, "document", "cadence", *AS_OF)
    assert isinstance(cadence, list)
    latency = cli_json(lab_db, capsys, "document", "approval-latency")
    assert isinstance(latency, list)
    portfolio = cli_json(lab_db, capsys, "document", "owner-portfolio", *AS_OF)
    assert isinstance(portfolio, list)
    kinds = cli_json(lab_db, capsys, "document", "kind-mix")
    assert isinstance(kinds, list)
    unapproved = cli_json(lab_db, capsys, "document", "unapproved", *AS_OF)
    assert isinstance(unapproved, list)


def test_people_analytics_leaves(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    levels = cli_json(lab_db, capsys, "competency", "levels", *AS_OF)
    assert [row["level"] for row in levels] == [1, 2, 3, 4, 5]
    assessors = cli_json(lab_db, capsys, "competency", "assessors")
    assert isinstance(assessors, list)
    wave = cli_json(lab_db, capsys, "competency", "expiry-wave", *AS_OF)
    assert len(wave) == 8
    progression = cli_json(lab_db, capsys, "competency", "progression", *AS_OF)
    assert isinstance(progression, list)
    issuers = cli_json(lab_db, capsys, "certification", "issuers", *AS_OF)
    assert isinstance(issuers, list)
    titles = cli_json(lab_db, capsys, "certification", "titles", *AS_OF)
    assert isinstance(titles, list)
    portfolios = cli_json(lab_db, capsys, "certification", "portfolios", *AS_OF)
    assert isinstance(portfolios, list)
    validity = cli_json(lab_db, capsys, "certification", "validity")
    assert isinstance(validity, list)
    revocations = cli_json(lab_db, capsys, "certification", "revocations")
    assert revocations == []


def test_audit_and_branch_analytics_leaves(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pace = cli_json(lab_db, capsys, "internal-audit", "closure-pace", *AS_OF)
    assert {row["severity"] for row in pace} == {"observation", "minor", "major"}
    auditors = cli_json(lab_db, capsys, "internal-audit", "auditors")
    assert isinstance(auditors, list)
    evidence = cli_json(lab_db, capsys, "internal-audit", "evidence-quality")
    assert len(evidence) == 3
    scopes = cli_json(lab_db, capsys, "internal-audit", "scope-load", *AS_OF)
    assert isinstance(scopes, list)
    bands = cli_json(lab_db, capsys, "internal-audit", "ageing-bands", *AS_OF)
    assert len(bands) == 4
    routes = cli_json(lab_db, capsys, "branch", "route-pace")
    assert isinstance(routes, list)
    flow = cli_json(lab_db, capsys, "branch", "flow", *AS_OF)
    assert isinstance(flow, list)
    condition = cli_json(lab_db, capsys, "branch", "condition")
    assert isinstance(condition, list)
    entities = cli_json(lab_db, capsys, "branch", "entity-mix")
    assert isinstance(entities, list)
    dispatchers = cli_json(lab_db, capsys, "branch", "dispatchers", *AS_OF)
    assert isinstance(dispatchers, list)


def test_credit_and_training_analytics_leaves(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    duration = cli_json(lab_db, capsys, "customer", "hold-duration", *AS_OF)
    assert {row["source"] for row in duration} == {"manual", "level4"}
    repeats = cli_json(lab_db, capsys, "customer", "repeat-holds", *AS_OF)
    assert repeats == []
    placers = cli_json(lab_db, capsys, "customer", "hold-placers", *AS_OF)
    assert isinstance(placers, list)
    active = cli_json(lab_db, capsys, "customer", "active-holds", *AS_OF)
    assert isinstance(active, list)
    releases = cli_json(lab_db, capsys, "customer", "hold-releases")
    assert isinstance(releases, list)
    providers = cli_json(lab_db, capsys, "training", "providers")
    assert isinstance(providers, list)
    courses = cli_json(lab_db, capsys, "training", "courses")
    assert isinstance(courses, list)
    recency = cli_json(lab_db, capsys, "training", "recency", *AS_OF)
    assert isinstance(recency, list)
    gaps = cli_json(lab_db, capsys, "training", "certificate-gaps")
    assert isinstance(gaps, list)
    concentration = cli_json(lab_db, capsys, "training", "concentration")
    assert isinstance(concentration, list)


def test_analytics_leaves_read_seeded_rows(
    lab_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command_json(
        lab_db,
        capsys,
        "complaint receive --actor alice --customer 1 --code CMP-CLI"
        " --on 2026-12-01 --channel email --category turnaround"
        " --description late --severity critical",
    )
    queue = cli_json(lab_db, capsys, "complaint", "breach-queue", *AS_OF)
    assert queue[0]["code"] == "CMP-CLI"
    assert queue[0]["action"] == "acknowledge today"
    pace = cli_json(lab_db, capsys, "complaint", "category-pace")
    assert pace[0]["category"] == "turnaround"
    assert pace[0]["critical"] == 1
    command_json(
        lab_db,
        capsys,
        "consumable create --actor alice --code WIPE-CLI --name Wipes"
        " --unit pack --reorder-level 2",
    )
    items = cli_json(lab_db, capsys, "consumable", "stock")
    wipe = next(row for row in items if row["code"] == "WIPE-CLI")
    assert wipe["balance"] == 0
    dead = cli_json(lab_db, capsys, "consumable", "dead-stock", *AS_OF)
    assert all(row["code"] != "WIPE-CLI" for row in dead)
