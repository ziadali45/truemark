"""Structured error tracking: recording, summary, prune, CLI wiring."""

from pathlib import Path

import pytest

from helpers import cli_json, drain, run_cli
from truemark import cli as cli_module
from truemark.error_events import (
    error_summary,
    get_error_event,
    list_error_events,
    prune_error_events,
    record_error,
    record_unhandled,
    unhandled_message,
)
from truemark.errors import NotFoundError, ValidationError
from truemark.store import Store


def _seed(store: Store) -> None:
    record_error(
        store,
        code="not_found",
        command="job show",
        message="job not found: 9",
        actor="alice",
        exit_code=2,
        occurred_at="2026-12-01T09:00:00+00:00",
    )
    record_error(
        store,
        code="blocked",
        command="job transition",
        message="checklist incomplete",
        actor="bob",
        exit_code=1,
        occurred_at="2026-12-02T10:30:00+00:00",
    )
    record_error(
        store,
        code="not_found",
        command="customer show",
        message="customer not found: 4",
        exit_code=2,
        occurred_at="2026-12-03T11:15:00+00:00",
    )


def test_record_and_filter_events(store: Store) -> None:
    _seed(store)
    newest = list_error_events(store)
    assert [event.code for event in newest] == ["not_found", "blocked", "not_found"]
    assert newest[0].actor == ""
    assert [e.command for e in list_error_events(store, code="blocked")] == ["job transition"]
    assert len(list_error_events(store, actor="alice")) == 1
    window = list_error_events(store, since="2026-12-02", until="2026-12-02")
    assert [event.actor for event in window] == ["bob"]
    assert get_error_event(store, newest[1].id).exit_code == 1
    with pytest.raises(NotFoundError):
        get_error_event(store, 999)
    with pytest.raises(ValidationError):
        list_error_events(store, since="2026-12-05", until="2026-12-01")


def test_record_rejects_untyped_exit_code(store: Store) -> None:
    with pytest.raises(ValidationError):
        record_error(store, code="x", command="job show", message="boom", exit_code=0)
    long_message = "detail " * 200
    event = record_error(
        store, code="conflict", command="job create", message=long_message, exit_code=1
    )
    assert len(event.message) == 500


def test_record_unhandled_keeps_type_command_and_actor(store: Store) -> None:
    event = record_unhandled(
        store, command="job show", actor="alice", error=RuntimeError("index exploded")
    )
    assert (event.code, event.exit_code) == ("unhandled_error", 2)
    assert event.message == "RuntimeError: index exploded"
    assert (event.command, event.actor) == ("job show", "alice")
    blank = record_unhandled(store, command="health", actor="", error=ValueError())
    assert blank.message == "ValueError: (no message)"
    assert unhandled_message(KeyError("k")) == "KeyError: 'k'"
    with pytest.raises(ValidationError):
        record_unhandled(store, command="job show", actor="alice", error=ValidationError("x"))
    with pytest.raises(ValidationError):
        record_unhandled(store, command="job show", actor="alice", error=KeyboardInterrupt())
    with pytest.raises(ValidationError):
        record_unhandled(store, command="job show", actor="alice", error=SystemExit(2))
    summary = error_summary(store)
    assert [(row.key, row.events) for row in summary] == [("unhandled_error", 2)]


def test_summary_groups_by_dimension(store: Store) -> None:
    _seed(store)
    by_code = error_summary(store)
    assert [(row.key, row.events) for row in by_code] == [("not_found", 2), ("blocked", 1)]
    assert by_code[0].first_seen.startswith("2026-12-01")
    assert by_code[0].last_seen.startswith("2026-12-03")
    by_actor = {row.key: row.events for row in error_summary(store, by="actor")}
    assert by_actor == {"alice": 1, "bob": 1, "(none)": 1}
    recent = error_summary(store, by="command", since="2026-12-03")
    assert [(row.key, row.events) for row in recent] == [("customer show", 1)]
    with pytest.raises(ValidationError):
        error_summary(store, by="message")


def test_prune_deletes_old_events_and_audits(store: Store) -> None:
    _seed(store)
    result = prune_error_events(store, actor="alice", before="2026-12-03")
    assert (result.deleted, result.remaining) == (2, 1)
    assert [event.command for event in list_error_events(store)] == ["customer show"]
    entries = store.list_audit(action="error_event.prune")
    assert len(entries) == 1
    assert "deleted 2" in entries[0].detail
    again = prune_error_events(store, actor="alice", before="2026-12-03")
    assert again.deleted == 0


def test_cli_records_typed_failures(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(lab_db, "job", "show", "99") == 2
    drain(capsys)
    assert run_cli(lab_db, "customer", "show", "77", "--json") == 2
    drain(capsys)
    rows = cli_json(lab_db, capsys, "error", "list")
    assert [row["code"] for row in rows] == ["not_found", "not_found"]
    assert {row["command"] for row in rows} == {"job show", "customer show"}
    shown = cli_json(lab_db, capsys, "error", "show", str(rows[0]["id"]))
    assert shown["exit_code"] == 2
    summary = cli_json(lab_db, capsys, "error", "summary", "--by", "command")
    assert {row["key"] for row in summary} == {"job show", "customer show"}


def test_cli_records_unhandled_exceptions(
    lab_db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(store: Store) -> object:
        raise RuntimeError("health probe exploded")

    monkeypatch.setattr(cli_module, "check_health", explode)
    assert run_cli(lab_db, "health", "--json") == 2
    captured = capsys.readouterr()
    assert '"unhandled_error"' in captured.out
    assert "RuntimeError: health probe exploded" in captured.out
    monkeypatch.undo()
    rows = cli_json(lab_db, capsys, "error", "list", "--code", "unhandled_error")
    assert [(row["command"], row["exit_code"]) for row in rows] == [("health", 2)]
    shown = cli_json(lab_db, capsys, "error", "show", str(rows[0]["id"]))
    assert shown["message"] == "RuntimeError: health probe exploded"
    summary = cli_json(lab_db, capsys, "error", "summary")
    assert summary[0]["key"] == "unhandled_error"


def test_cli_unwritable_log_file_is_recorded(
    lab_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli_module.main(["--db", str(lab_db), "--log-file", str(tmp_path), "health"])
    assert code == 2
    assert "unhandled_error" in capsys.readouterr().err
    rows = cli_json(lab_db, capsys, "error", "list", "--code", "unhandled_error")
    assert [row["command"] for row in rows] == ["health"]
    shown = cli_json(lab_db, capsys, "error", "show", str(rows[0]["id"]))
    assert "IsADirectoryError" in shown["message"] or "PermissionError" in shown["message"]


def test_cli_prune_and_missing_database(
    lab_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_cli(lab_db, "job", "show", "99") == 2
    drain(capsys)
    pruned = cli_json(
        lab_db, capsys, "error", "prune", "--actor", "alice", "--before", "2999-01-01"
    )
    assert pruned["deleted"] == 1
    assert cli_json(lab_db, capsys, "error", "list") == []
    missing = tmp_path / "absent.db"
    assert run_cli(missing, "job", "show", "1") == 2
    drain(capsys)
    assert not missing.exists()


def test_summary_by_exit_code_and_day(store: Store) -> None:
    _seed(store)
    by_exit = error_summary(store, by="exit_code")
    assert [(row.key, row.events) for row in by_exit] == [("2", 2), ("1", 1)]
    by_day = error_summary(store, by="day")
    assert [row.key for row in by_day] == ["2026-12-03", "2026-12-02", "2026-12-01"]
    assert all(row.events == 1 for row in by_day)
    recent_days = error_summary(store, by="day", since="2026-12-02")
    assert [row.key for row in recent_days] == ["2026-12-03", "2026-12-02"]


def test_cli_summary_dimensions(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(lab_db, "job", "show", "99") == 2
    drain(capsys)
    by_exit = cli_json(lab_db, capsys, "error", "summary", "--by", "exit_code")
    assert [(row["key"], row["events"]) for row in by_exit] == [("2", 1)]
    by_day = cli_json(lab_db, capsys, "error", "summary", "--by", "day")
    assert len(by_day) == 1 and by_day[0]["events"] == 1


def test_list_filter_by_exit_code(store: Store) -> None:
    _seed(store)
    assert [event.code for event in list_error_events(store, exit_code=1)] == ["blocked"]
    assert len(list_error_events(store, exit_code=2)) == 2
    with pytest.raises(ValidationError):
        list_error_events(store, exit_code=0)
    with pytest.raises(ValidationError):
        list_error_events(store, exit_code=3)


def test_cli_list_exit_code_filter(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(lab_db, "job", "show", "99") == 2
    drain(capsys)
    rows = cli_json(lab_db, capsys, "error", "list", "--exit-code", "2")
    assert [row["code"] for row in rows] == ["not_found"]
    assert cli_json(lab_db, capsys, "error", "list", "--exit-code", "1") == []
