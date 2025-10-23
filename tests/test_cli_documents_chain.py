"""CLI flow for document approval chains."""

import json
from pathlib import Path
from typing import Any

import pytest

from helpers import run_command


def _json(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> Any:
    code, out = run_command(db, capsys, command + " --json")
    assert code == 0, out
    return json.loads(out)


def test_document_chain_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_command(db, capsys, "init")[0] == 0
    created = _json(
        db,
        capsys,
        "document create --actor alice --code SOP-CLI --title 'CLI SOP'"
        " --kind procedure --owner quality-manager --created-on 2026-01-15",
    )
    assert created["code"] == "SOP-CLI"
    revision = _json(
        db,
        capsys,
        "document revise 1 --actor author-a --summary Initial --created-on 2026-01-20",
    )
    chain = _json(
        db,
        capsys,
        f"document chain-start {revision['id']} --actor alice --on 2026-02-01"
        " --step reviewer:rev-a:2026-02-05 --step approver:quality-manager:2026-02-10"
        " --effective-on 2026-03-01",
    )
    assert chain["status"] == "open"
    overdue = _json(db, capsys, "document approvals-overdue --as-of 2026-02-08")
    assert [row["assignee"] for row in overdue] == ["rev-a"]
    steps = _json(db, capsys, f"document chain-steps {chain['id']}")
    assert [step["role"] for step in steps] == ["reviewer", "approver"]
    early = run_command(
        db,
        capsys,
        f"document chain-decide {steps[1]['id']} --actor quality-manager"
        " --decision approve --on 2026-02-08",
    )[0]
    assert early == 1
    first = _json(
        db,
        capsys,
        f"document chain-decide {steps[0]['id']} --actor rev-a --decision approve --on 2026-02-08",
    )
    assert first["status"] == "approved"
    final = _json(
        db,
        capsys,
        f"document chain-decide {steps[1]['id']} --actor quality-manager"
        " --decision approve --on 2026-02-09",
    )
    assert final["status"] == "approved"
    revisions = _json(db, capsys, "document revisions 1")
    assert revisions[0]["status"] == "approved"
    assert revisions[0]["effective_on"] == "2026-03-01"
