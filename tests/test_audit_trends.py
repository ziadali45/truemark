"""Finding recurrence, clause history, trend and escalation."""

from pathlib import Path

import pytest

from helpers import ACTOR, cli_exit, cli_json, make_audit, make_finding
from truemark.audit_findings import close_finding
from truemark.audit_trends import (
    clause_history,
    clause_key,
    escalate_clause,
    escalation_summary,
    list_escalations,
    recurrence_report,
    transition_escalation,
    trend_report,
)
from truemark.errors import BlockedError, InvalidTransitionError, ValidationError
from truemark.store import Store


def _audit(store: Store, code: str, planned_on: str) -> int:
    return make_audit(store, code, planned_on, started=True).id


def _finding(
    store: Store, audit_id: int, code: str, clause: str, severity: str, raised_on: str
) -> int:
    return make_finding(store, audit_id, code, severity, raised_on, clause).id


def _seed_recurrence(store: Store) -> None:
    first = _audit(store, "IA-25-1", "2025-02-01")
    closed = _finding(store, first, "F-1", "7.1.3", "minor", "2025-02-10")
    close_finding(
        store,
        actor=ACTOR,
        finding_id=closed,
        closed_on="2025-03-01",
        closure_note="Replaced worn seals",
    )
    second = _audit(store, "IA-25-2", "2025-09-01")
    _finding(store, second, "F-2", "7.1.3", "major", "2025-09-15")
    _finding(store, second, "F-3", "8.5", "minor", "2025-09-16")
    third = _audit(store, "IA-26-1", "2026-01-10")
    _finding(store, third, "F-4", " 7.1.3 ", "minor", "2026-01-20")
    _finding(store, third, "F-5", "8.5", "minor", "2026-01-21")


def test_clause_key_normalises_spacing_and_case() -> None:
    assert clause_key("  ISO   17025 7.1 ") == "iso 17025 7.1"
    assert clause_key("") == ""


def test_recurrence_flags_repeat_after_closure_as_critical(store: Store) -> None:
    _seed_recurrence(store)
    report = recurrence_report(store, as_of="2026-02-01")
    assert [entry.clause for entry in report] == ["7.1.3", "8.5"]
    worst = report[0]
    assert worst.occurrences == 3
    assert worst.audits_spanned == 3
    assert worst.open_count == 2
    assert worst.closed_count == 1
    assert worst.major_count == 1
    assert worst.repeat_after_closure is True
    assert worst.level == "critical"
    assert str(worst.first_raised_on) == "2025-02-10"
    assert str(worst.last_raised_on) == "2026-01-20"
    assert report[1].level == "watch"
    assert report[1].repeat_after_closure is False


def test_recurrence_window_and_minimum_filter(store: Store) -> None:
    _seed_recurrence(store)
    narrow = recurrence_report(store, as_of="2026-02-01", window_days=120)
    assert narrow == []
    strict = recurrence_report(store, as_of="2026-02-01", min_occurrences=3)
    assert [entry.clause for entry in strict] == ["7.1.3"]
    with pytest.raises(ValidationError, match="window_days"):
        recurrence_report(store, as_of="2026-02-01", window_days=10)
    with pytest.raises(ValidationError, match="min_occurrences"):
        recurrence_report(store, as_of="2026-02-01", min_occurrences=1)


def test_clause_history_is_chronological_with_days_open(store: Store) -> None:
    _seed_recurrence(store)
    history = clause_history(store, clause="7.1.3", as_of="2026-02-01")
    assert [entry.finding_code for entry in history] == ["F-1", "F-2", "F-4"]
    assert history[0].audit_code == "IA-25-1"
    assert history[0].days_open == 19
    assert history[1].closed_on is None
    assert history[1].days_open == 139
    assert clause_history(store, clause="9.9", as_of="2026-02-01") == []
    with pytest.raises(ValidationError, match="blank"):
        clause_history(store, clause="  ", as_of="2026-02-01")


def test_trend_report_quarters_flow_and_open_balance(store: Store) -> None:
    _seed_recurrence(store)
    trend = trend_report(store, as_of="2026-02-01", quarters=4)
    assert [entry.period for entry in trend] == ["2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1"]
    assert [entry.raised for entry in trend] == [0, 2, 0, 2]
    assert trend[1].majors == 1
    assert trend[1].major_share_pct == 50.0
    assert trend[1].open_at_period_end == 2
    assert trend[3].open_at_period_end == 4
    assert trend[0].median_days_to_close is None
    early = trend_report(store, as_of="2025-03-31", quarters=1)
    assert early[0].period == "2025-Q1"
    assert early[0].closed == 1
    assert early[0].median_days_to_close == 19.0
    with pytest.raises(ValidationError, match="quarters"):
        trend_report(store, as_of="2026-02-01", quarters=0)


def _escalate(store: Store, code: str = "ESC-1", clause: str = "7.1.3") -> int:
    escalation = escalate_clause(
        store,
        actor=ACTOR,
        code=code,
        clause=clause,
        raised_on="2026-02-01",
        note="Third failure on environmental control",
    )
    return escalation.id


def test_escalation_freezes_evidence_and_lifecycle(store: Store) -> None:
    _seed_recurrence(store)
    escalation_id = _escalate(store)
    listed = list_escalations(store, status="open")
    assert len(listed) == 1
    frozen = listed[0]
    assert frozen.code == "ESC-1"
    assert frozen.level == "critical"
    assert frozen.occurrences == 3
    assert frozen.audits_spanned == 3
    assert frozen.repeat_after_closure is True
    assert frozen.raised_by == ACTOR
    acknowledged = transition_escalation(
        store, actor="qm", escalation_id=escalation_id, target="acknowledged", on="2026-02-03"
    )
    assert acknowledged.status == "acknowledged"
    assert acknowledged.acknowledged_by == "qm"
    closed = transition_escalation(
        store,
        actor="qm",
        escalation_id=escalation_id,
        target="closed",
        on="2026-03-01",
        note="CAPA verified effective",
    )
    assert closed.status == "closed"
    assert closed.note == "CAPA verified effective"
    assert list_escalations(store, status="closed")[0].id == escalation_id


def test_escalation_refuses_watch_unknown_and_duplicate(store: Store) -> None:
    _seed_recurrence(store)
    with pytest.raises(BlockedError, match="watch level"):
        _escalate(store, code="ESC-W", clause="8.5")
    with pytest.raises(BlockedError, match="no recurrence"):
        _escalate(store, code="ESC-X", clause="9.9")
    with pytest.raises(ValidationError, match="blank"):
        _escalate(store, code="ESC-B", clause=" ")
    _escalate(store)
    with pytest.raises(BlockedError, match="already escalated"):
        _escalate(store, code="ESC-2")


def test_escalation_transition_guards(store: Store) -> None:
    _seed_recurrence(store)
    escalation_id = _escalate(store)
    with pytest.raises(InvalidTransitionError, match="not acknowledged"):
        transition_escalation(
            store, actor=ACTOR, escalation_id=escalation_id, target="closed", on="2026-02-02"
        )
    with pytest.raises(ValidationError, match="before raised_on"):
        transition_escalation(
            store,
            actor=ACTOR,
            escalation_id=escalation_id,
            target="acknowledged",
            on="2026-01-01",
        )
    with pytest.raises(ValidationError, match="target"):
        transition_escalation(
            store, actor=ACTOR, escalation_id=escalation_id, target="open", on="2026-02-02"
        )
    with pytest.raises(ValidationError, match="status"):
        list_escalations(store, status="pending")


def test_trend_cli_round_trip(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with Store.open(db, create=True) as seeded:
        _seed_recurrence(seeded)
    recurrence = cli_json(
        db, capsys, "internal-audit", "finding-recurrence", "--as-of", "2026-02-01"
    )
    assert recurrence[0]["clause"] == "7.1.3"
    assert recurrence[0]["level"] == "critical"
    history = cli_json(
        db,
        capsys,
        "internal-audit",
        "clause-history",
        "--clause",
        "7.1.3",
        "--as-of",
        "2026-02-01",
    )
    assert [row["finding_code"] for row in history] == ["F-1", "F-2", "F-4"]
    trend = cli_json(
        db,
        capsys,
        "internal-audit",
        "finding-trend",
        "--as-of",
        "2026-02-01",
        "--quarters",
        "4",
    )
    assert [row["raised"] for row in trend] == [0, 2, 0, 2]
    escalate = ("internal-audit", "finding-escalate", "--actor", ACTOR, "--on", "2026-02-01")
    escalated = cli_json(db, capsys, *escalate, "--code", "ESC-CLI", "--clause", "7.1.3")
    assert escalated["status"] == "open"
    listed = cli_json(db, capsys, "internal-audit", "finding-escalations", "--status", "open")
    assert listed[0]["code"] == "ESC-CLI"
    moved = cli_json(
        db,
        capsys,
        "internal-audit",
        "finding-escalation-transition",
        str(escalated["id"]),
        "--actor",
        ACTOR,
        "--to",
        "acknowledged",
        "--on",
        "2026-02-02",
    )
    assert moved["status"] == "acknowledged"
    refused = cli_exit(db, capsys, *escalate, "--code", "ESC-W", "--clause", "8.5")
    assert refused != 0


def test_escalation_summary_by_level(store: Store) -> None:
    _seed_recurrence(store)
    empty = {row.level: row for row in escalation_summary(store)}
    assert empty["critical"].escalations == 0
    assert empty["critical"].oldest_open_on is None
    escalation_id = _escalate(store)
    open_summary = {row.level: row for row in escalation_summary(store)}
    critical = open_summary["critical"]
    assert critical.escalations == 1
    assert critical.still_open == 1
    assert critical.repeat_after_closure == 1
    assert str(critical.oldest_open_on) == "2026-02-01"
    assert critical.median_days_to_close is None
    transition_escalation(
        store,
        actor=ACTOR,
        escalation_id=escalation_id,
        target="acknowledged",
        on="2026-02-03",
    )
    transition_escalation(
        store, actor=ACTOR, escalation_id=escalation_id, target="closed", on="2026-03-03"
    )
    closed = {row.level: row for row in escalation_summary(store)}["critical"]
    assert closed.still_open == 0
    assert closed.oldest_open_on is None
    assert closed.median_days_to_close == 30.0
    assert open_summary["watch"].escalations == 0
