"""Audit, CAPA and document CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import cli_json, drain, run_cli, seeded_cli


def test_audit_capa_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    created = cli_json(
        db,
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
        db, capsys, "internal-audit", "start", "1", "--actor", "alice", "--on", "2026-12-02"
    )
    assert started["status"] == "in_progress"
    finding = cli_json(
        db,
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
        db,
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
    assert run_cli(db, "capa", "complete", "1", "--actor", "sam", "--on", "2026-12-15") == 0
    drain(capsys)
    # Self-verification by the owner is a negative answer.
    assert run_cli(db, "capa", "verify", "1", "--actor", "sam", "--on", "2026-12-16") == 1
    drain(capsys)
    verified = cli_json(db, capsys, "capa", "verify", "1", "--actor", "qm", "--on", "2026-12-16")
    assert verified["status"] == "verified"
    summary = cli_json(db, capsys, "internal-audit", "summary", "1", "--as-of", "2026-12-25")
    assert summary["findings"] == 1 and summary["capa_verified"] == 1


def test_document_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seeded_cli(db, capsys)
    created = cli_json(
        db,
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
        db,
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
        db, capsys, "document", "approve", "1", "--actor", "qm", "--on", "2026-02-01"
    )
    assert approved["next_review_on"] == "2027-02-01"
    due = cli_json(db, capsys, "document", "review-due", "--as-of", "2027-03-01")
    assert due[0]["document_code"] == "SOP-1" and due[0]["overdue"] is True
    assert [d["code"] for d in cli_json(db, capsys, "document", "list")] == ["SOP-1"]
