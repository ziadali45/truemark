"""Audit, CAPA and document CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_exit, cli_json


def test_audit_capa_flow_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    created = cli_json(
        lab_db,
        capsys,
        "internal-audit",
        "create",
        "--actor",
        "alice",
        "--code",
        "IA-1",
        "--title",
        "Annual audit",
        "--scope",
        "QMS",
        "--lead-auditor",
        "qm",
        "--planned-on",
        "2026-12-01",
    )
    assert created["status"] == "planned"
    started = cli_json(
        lab_db, capsys, "internal-audit", "start", "1", "--actor", "alice", "--on", "2026-12-02"
    )
    assert started["status"] == "in_progress"
    finding = cli_json(
        lab_db,
        capsys,
        "internal-audit",
        "raise-finding",
        "--actor",
        "alice",
        "--audit",
        "1",
        "--code",
        "F-1",
        "--severity",
        "minor",
        "--description",
        "Labels",
        "--on",
        "2026-12-03",
    )
    assert finding["severity"] == "minor"
    cli_json(
        lab_db,
        capsys,
        "capa",
        "create",
        "--actor",
        "alice",
        "--code",
        "CAPA-1",
        "--kind",
        "corrective",
        "--description",
        "Fix labels",
        "--owner",
        "sam",
        "--due-on",
        "2026-12-20",
        "--finding",
        "1",
    )
    assert (
        cli_exit(lab_db, capsys, "capa", "complete", "1", "--actor", "sam", "--on", "2026-12-15")
        == 0
    )
    # Self-verification by the owner is a negative answer.
    assert (
        cli_exit(lab_db, capsys, "capa", "verify", "1", "--actor", "sam", "--on", "2026-12-16") == 1
    )
    verified = cli_json(
        lab_db, capsys, "capa", "verify", "1", "--actor", "qm", "--on", "2026-12-16"
    )
    assert verified["status"] == "verified"
    summary = cli_json(lab_db, capsys, "internal-audit", "summary", "1", "--as-of", "2026-12-25")
    assert summary["findings"] == 1 and summary["capa_verified"] == 1


def test_document_flow_via_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    created = cli_json(
        lab_db,
        capsys,
        "document",
        "create",
        "--actor",
        "alice",
        "--code",
        "SOP-1",
        "--title",
        "SOP",
        "--kind",
        "procedure",
        "--owner",
        "qm",
        "--created-on",
        "2026-01-15",
    )
    assert created["status"] == "active"
    revised = cli_json(
        lab_db,
        capsys,
        "document",
        "revise",
        "1",
        "--actor",
        "author-a",
        "--summary",
        "Initial",
        "--created-on",
        "2026-01-20",
    )
    assert revised["revision"] == 1
    approved = cli_json(
        lab_db, capsys, "document", "approve", "1", "--actor", "qm", "--on", "2026-02-01"
    )
    assert approved["next_review_on"] == "2027-02-01"
    due = cli_json(lab_db, capsys, "document", "review-due", "--as-of", "2027-03-01")
    assert due[0]["document_code"] == "SOP-1" and due[0]["overdue"] is True
    assert [d["code"] for d in cli_json(lab_db, capsys, "document", "list")] == ["SOP-1"]
