"""Disposition queue, legal-hold guard and execution ledger."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_exit, cli_json, make_audit, make_finding
from truemark.audit_findings import close_finding
from truemark.errors import BlockedError, ValidationError
from truemark.legal_holds import place_hold, release_hold
from truemark.retention_disposition import (
    DispositionExecution,
    disposition_queue,
    execute_disposition,
    execution_lines,
    execution_summary,
    list_executions,
    queue_summary,
)
from truemark.retention_policy import set_policy
from truemark.store import Store

FINDINGS = "audit_findings"
AS_OF = "2026-02-01"


def _closed_finding(store: Store, audit_id: int, code: str, raised_on: str) -> int:
    finding = make_finding(store, audit_id, code, "minor", raised_on)
    close = {"actor": ACTOR, "finding_id": finding.id, "closed_on": raised_on}
    close_finding(store, closure_note="Corrected and verified", **close)
    return finding.id


def _hold(store: Store, code: str, record_id: int) -> int:
    hold = place_hold(
        store,
        actor=ACTOR,
        code=code,
        record_type=FINDINGS,
        record_id=record_id,
        reason="Litigation",
        placed_on="2025-01-01",
    )
    return hold.id


def _seed_due(store: Store) -> dict[str, int]:
    audit = make_audit(store, "IA-2018", "2018-01-01", started=True)
    ids = {
        "oldest": _closed_finding(store, audit.id, "F-OLD-1", "2018-01-05"),
        "held": _closed_finding(store, audit.id, "F-OLD-2", "2018-02-01"),
        "newer": _closed_finding(store, audit.id, "F-OLD-3", "2018-03-01"),
    }
    recent = make_audit(store, "IA-2024", "2024-06-01", started=True)
    ids["recent"] = _closed_finding(store, recent.id, "F-NEW", "2024-06-10")
    return ids


def _execute(
    store: Store,
    code: str,
    *,
    record_type: str = "audit_findings",
    method: str = "archive",
    executed_on: str = "2026-02-02",
    limit: int = 100,
) -> DispositionExecution:
    fields = {
        "actor": ACTOR,
        "code": code,
        "record_type": record_type,
        "method": method,
        "as_of": AS_OF,
        "executed_on": executed_on,
        "limit": limit,
    }
    return execute_disposition(store, **fields)


def test_queue_lists_due_oldest_first_and_flags_held(store: Store) -> None:
    ids = _seed_due(store)
    _hold(store, "HOLD-1", ids["held"])
    queue = disposition_queue(store, as_of=AS_OF, record_type=FINDINGS)
    assert [row.record_id for row in queue] == [ids["oldest"], ids["held"], ids["newer"]]
    assert [row.held for row in queue] == [False, True, False]
    assert str(queue[0].cutoff_on) == "2019-02-01"
    assert queue[0].days_overdue == 392
    summary = {row.record_type: row for row in queue_summary(store, as_of=AS_OF)}
    findings = summary[FINDINGS]
    assert (findings.due, findings.held, findings.executable) == (3, 1, 2)
    assert str(findings.oldest_on) == "2018-01-05"
    assert summary["invoices"].due == 0
    assert summary["invoices"].oldest_on is None


def test_queue_respects_policy_years_and_limit(store: Store) -> None:
    _seed_due(store)
    policy = {"actor": ACTOR, "record_type": FINDINGS, "basis": "Accreditation"}
    set_policy(store, retention_years=10, on="2026-01-01", **policy)
    assert disposition_queue(store, as_of=AS_OF, record_type=FINDINGS) == []
    set_policy(store, retention_years=7, on="2026-01-02", **policy)
    assert len(disposition_queue(store, as_of=AS_OF, limit=2)) == 2
    with pytest.raises(ValidationError, match="limit"):
        disposition_queue(store, as_of=AS_OF, limit=0)
    with pytest.raises(ValidationError, match="unknown record type"):
        disposition_queue(store, as_of=AS_OF, record_type="widgets")


def test_execution_skips_held_and_never_repeats(store: Store) -> None:
    ids = _seed_due(store)
    hold_id = _hold(store, "HOLD-2", ids["held"])
    first = _execute(store, "DISP-1", limit=1)
    assert first.executed_count == 1
    assert first.held_skipped == 1
    lines = execution_lines(store, first.id)
    assert [line.record_id for line in lines] == [ids["oldest"]]
    second = _execute(store, "DISP-2", method="destroy")
    assert [line.record_id for line in execution_lines(store, second.id)] == [ids["newer"]]
    with pytest.raises(BlockedError, match="1 held"):
        _execute(store, "DISP-3")
    release_hold(store, actor=ACTOR, hold_id=hold_id, released_on="2026-02-03", reason="Settled")
    third = _execute(store, "DISP-3", executed_on="2026-02-04")
    assert [line.record_id for line in execution_lines(store, third.id)] == [ids["held"]]
    assert disposition_queue(store, as_of=AS_OF, record_type=FINDINGS) == []
    listed = list_executions(store, record_type=FINDINGS)
    assert [row.code for row in listed] == ["DISP-1", "DISP-2", "DISP-3"]


def test_execution_guards(store: Store) -> None:
    _seed_due(store)
    with pytest.raises(ValidationError, match="method"):
        _execute(store, "DISP-X", method="shred")
    with pytest.raises(ValidationError, match="before as_of"):
        _execute(store, "DISP-X", executed_on="2026-01-01")
    with pytest.raises(ValidationError, match="limit"):
        _execute(store, "DISP-X", limit=501)
    with pytest.raises(ValidationError, match="unknown record type"):
        _execute(store, "DISP-X", record_type="widgets")
    with pytest.raises(BlockedError, match="no executable"):
        _execute(store, "DISP-X", record_type="invoices")
    with pytest.raises(ValidationError, match="unknown record type"):
        list_executions(store, record_type="widgets")


def test_disposition_cli_round_trip(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with Store.open(db, create=True) as seeded:
        ids = _seed_due(seeded)
        _hold(seeded, "HOLD-CLI", ids["held"])
    queue = cli_json(
        db,
        capsys,
        "retention",
        "disposition-queue",
        "--as-of",
        AS_OF,
        "--record-type",
        FINDINGS,
    )
    assert [row["record_id"] for row in queue] == [ids["oldest"], ids["held"], ids["newer"]]
    assert [row["held"] for row in queue] == [False, True, False]
    summary = cli_json(db, capsys, "retention", "disposition-summary", "--as-of", AS_OF)
    findings = next(row for row in summary if row["record_type"] == FINDINGS)
    assert (findings["due"], findings["held"], findings["executable"]) == (3, 1, 2)
    execute = (
        "retention",
        "disposition-execute",
        "--actor",
        ACTOR,
        "--record-type",
        FINDINGS,
        "--method",
        "archive",
        "--as-of",
        AS_OF,
        "--on",
        "2026-02-02",
    )
    executed = cli_json(db, capsys, *execute, "--code", "DISP-CLI")
    assert executed["executed_count"] == 2
    assert executed["held_skipped"] == 1
    lines = cli_json(db, capsys, "retention", "disposition-lines", str(executed["id"]))
    assert [row["record_id"] for row in lines] == [ids["oldest"], ids["newer"]]
    listed = cli_json(db, capsys, "retention", "disposition-executions")
    assert listed[0]["code"] == "DISP-CLI"
    refused = cli_exit(db, capsys, *execute, "--code", "DISP-CLI-2")
    assert refused != 0
    history = cli_json(db, capsys, "retention", "disposition-history")
    assert history == [
        {
            "record_type": FINDINGS,
            "method": "archive",
            "executions": 1,
            "records_dispositioned": 2,
            "held_skipped": 1,
            "last_executed_on": "2026-02-02",
        }
    ]


def test_execution_summary_accumulates_skips(store: Store) -> None:
    ids = _seed_due(store)
    _hold(store, "HOLD-H", ids["held"])
    assert execution_summary(store) == []
    _execute(store, "DISP-H1", limit=1)
    _execute(store, "DISP-H2", method="destroy")
    summary = {(row.record_type, row.method): row for row in execution_summary(store)}
    archive = summary[(FINDINGS, "archive")]
    assert archive.executions == 1
    assert archive.records_dispositioned == 1
    assert archive.held_skipped == 1
    assert str(archive.last_executed_on) == "2026-02-02"
    destroy = summary[(FINDINGS, "destroy")]
    assert destroy.records_dispositioned == 1
    assert destroy.held_skipped == 1
    assert (FINDINGS, "return") not in summary
