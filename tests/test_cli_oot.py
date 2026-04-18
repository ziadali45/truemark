"""OOT impact CLI through the real entry point."""

from pathlib import Path

import pytest

from helpers import add_point_cli, cli_exit, cli_json, create_job_cli, record_cli


def test_oot_cli_flow(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_job_cli(lab_db)
    add_point_cli(lab_db)
    record_cli(lab_db, "as_found", "10.9")
    capsys.readouterr()

    def oot(*argv: str) -> dict[str, object]:
        result: dict[str, object] = cli_json(lab_db, capsys, "oot", *argv)
        return result

    opened = oot(
        "open",
        "--actor",
        "alice",
        "--code",
        "OOT-CLI",
        "--job",
        "1",
        "--opened-on",
        "2026-12-05",
        "--lookback-days",
        "180",
    )
    assert opened["severity"] == "major"
    assert cli_json(lab_db, capsys, "oot", "points", "1")[0]["label"] == "P1"
    assert oot("impact", "1")["certificates"] == []
    assessed = oot("assess", "1", "--actor", "bob", "--on", "2026-12-06", "--note", "checked")
    assert assessed["jobs_affected"] == 0
    assert len(cli_json(lab_db, capsys, "oot", "assessments", "1")) == 1
    decided = oot(
        "decide",
        "1",
        "--actor",
        "bob",
        "--decision",
        "notify_customer",
        "--decided-on",
        "2026-12-07",
        "--note",
        "drift confirmed",
    )
    assert decided["decision"] == "notify_customer"
    early = cli_exit(
        lab_db,
        capsys,
        "oot",
        "close",
        "1",
        "--actor",
        "alice",
        "--closed-on",
        "2026-12-08",
        "--note",
        "too soon",
    )
    assert early == 1  # customer not yet notified
    notified = oot(
        "notify", "1", "--actor", "alice", "--channel", "email", "--notified-on", "2026-12-08"
    )
    assert notified["notify_channel"] == "email"
    raised = oot("raise-nc", "1", "--actor", "alice", "--code", "NC-CLI-1")
    assert raised["nonconformance_id"] == 1
    action = oot(
        "add-action",
        "1",
        "--actor",
        "alice",
        "--title",
        "Send report",
        "--owner",
        "sam",
        "--due-on",
        "2026-12-10",
        "--created-on",
        "2026-12-08",
    )
    assert action["status"] == "open"
    overdue = cli_json(lab_db, capsys, "oot", "overdue", "--as-of", "2026-12-12")
    assert overdue[0]["days_overdue"] == 2
    done = oot("complete-action", "1", "--actor", "sam", "--on", "2026-12-12")
    assert done["status"] == "done"
    assert cli_json(lab_db, capsys, "oot", "actions", "1", "--status", "done")[0]["owner"] == "sam"
    closed = oot(
        "close",
        "1",
        "--actor",
        "alice",
        "--closed-on",
        "2026-12-13",
        "--note",
        "customer told, report sent",
    )
    assert closed["status"] == "closed"
    listing = cli_json(lab_db, capsys, "oot", "list", "--status", "closed")
    assert [row["code"] for row in listing] == ["OOT-CLI"]
    assert oot("show", "1")["code"] == "OOT-CLI"
    summary = cli_json(lab_db, capsys, "oot", "summary", "--as-of", "2026-12-20")
    buckets = {(row["dimension"], row["bucket"]): row["cases"] for row in summary}
    assert buckets[("decision", "notify_customer")] == 1
