"""Audit, CAPA and document CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import captured_json, drain, run_cli, seed_lab_cli


def test_audit_capa_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    create = [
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
        "--json",
    ]
    assert run_cli(db, *create) == 0
    assert captured_json(capsys)["status"] == "planned"
    assert (
        run_cli(
            db, "internal-audit", "start", "1", "--actor", "alice", "--on", "2026-12-02", "--json"
        )
        == 0
    )
    drain(capsys)
    raise_args = [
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
        "--json",
    ]
    assert run_cli(db, *raise_args) == 0
    assert captured_json(capsys)["severity"] == "minor"
    capa = [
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
        "--json",
    ]
    assert run_cli(db, *capa) == 0
    drain(capsys)
    assert run_cli(db, "capa", "complete", "1", "--actor", "sam", "--on", "2026-12-15") == 0
    drain(capsys)
    # Self-verification by the owner is a negative answer.
    assert run_cli(db, "capa", "verify", "1", "--actor", "sam", "--on", "2026-12-16") == 1
    drain(capsys)
    assert run_cli(db, "capa", "verify", "1", "--actor", "qm", "--on", "2026-12-16", "--json") == 0
    assert captured_json(capsys)["status"] == "verified"
    assert run_cli(db, "internal-audit", "summary", "1", "--as-of", "2026-12-25", "--json") == 0
    summary = captured_json(capsys)
    assert summary["findings"] == 1 and summary["capa_verified"] == 1


def test_document_flow_via_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_lab_cli(db)
    drain(capsys)
    create = [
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
        "--json",
    ]
    assert run_cli(db, *create) == 0
    assert captured_json(capsys)["status"] == "active"
    assert (
        run_cli(
            db,
            "document",
            "revise",
            "1",
            "--actor",
            "author-a",
            "--summary",
            "Initial",
            "--created-on",
            "2026-01-20",
            "--json",
        )
        == 0
    )
    assert captured_json(capsys)["revision"] == 1
    assert (
        run_cli(db, "document", "approve", "1", "--actor", "qm", "--on", "2026-02-01", "--json")
        == 0
    )
    approved = captured_json(capsys)
    assert approved["next_review_on"] == "2027-02-01"
    assert run_cli(db, "document", "review-due", "--as-of", "2027-03-01", "--json") == 0
    due = captured_json(capsys)
    assert due[0]["document_code"] == "SOP-1" and due[0]["overdue"] is True
    assert run_cli(db, "document", "list", "--json") == 0
    assert [d["code"] for d in captured_json(capsys)] == ["SOP-1"]
