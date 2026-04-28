"""Entry rules: definition, dry-run check, refusal on recording."""

from pathlib import Path
from typing import Any

import pytest

from helpers import ACTOR, cli_json, drain, run_cli
from truemark import entry_rules as rules
from truemark.errors import ConflictError, EntryRuleError, ValidationError
from truemark.measurements import add_point, record_reading
from truemark.specs import CalibrationJob
from truemark.store import Store


def _create(store: Store, **overrides: Any) -> rules.EntryRule:
    fields: dict[str, Any] = {
        "actor": ACTOR,
        "code": "LEN-MM",
        "parameter": "length",
        "minimum": "0",
        "maximum": "150",
        "unit": "mm",
        "resolution": "0.01",
        "sig_digits": 5,
    }
    return rules.create_rule(store, **{**fields, **overrides})


def test_rule_definition_and_live_uniqueness(store: Store) -> None:
    rule = _create(store)
    assert rules.get_rule_by_code(store, "LEN-MM").id == rule.id
    assert rules.find_rule(store, "length", "mm") == rule
    assert rules.find_rule(store, "length", "cm") is None
    with pytest.raises(ConflictError, match="already covers"):
        _create(store, code="LEN-2", maximum="10")
    with pytest.raises(ValidationError, match="must exceed"):
        _create(store, code="BAD", parameter="mass", minimum="10", maximum="10", unit="g")
    with pytest.raises(ValidationError, match="sig_digits"):
        _create(store, code="BAD2", parameter="mass", unit="g", sig_digits=99)
    rules.set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=False)
    assert rules.find_rule(store, "length", "mm") is None
    replacement = _create(store, code="LEN-2", maximum="200")
    with pytest.raises(ConflictError, match="already covers"):
        rules.set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=True)
    assert replacement.active


def test_update_and_clear_limits(store: Store) -> None:
    rule = _create(store)
    updated = rules.update_rule(
        store, actor=ACTOR, rule_id=rule.id, maximum="200", resolution="", sig_digits=0
    )
    assert str(updated.range_high) == "200"
    assert updated.resolution is None and updated.sig_digits is None
    assert str(updated.range_low) == "0"


def test_check_value_violations(store: Store) -> None:
    rule = _create(store)
    assert rules.check_value(rule, "10.25", "mm").ok
    bad = rules.check_value(rule, "200.001", "mm")
    assert not bad.ok and len(bad.violations) == 3
    assert any("outside range" in v for v in bad.violations)
    assert any("multiple of resolution" in v for v in bad.violations)
    digits = rules.check_value(rule, "10.1234", "mm")
    assert any("significant digits" in v for v in digits.violations)
    assert rules.significant_digits("0.0100") == 3
    assert rules.significant_digits("1000") == 1
    assert rules.significant_digits("0") == 1
    missing = rules.check_entry(store, parameter="mass", unit="g", value="1")
    assert not missing.ok and "no active entry rule" in missing.violations[0]


def _point(store: Store, job_id: int, label: str, parameter: str = "") -> int:
    spec = {"nominal": "10", "unit": "mm", "tolerance_plus": "0.5"}
    spec.update(tolerance_minus="0.5", uncertainty="0.1", parameter=parameter)
    return add_point(store, actor=ACTOR, job_id=job_id, label=label, **spec).id


def test_reading_refused_by_rule(store: Store, job: CalibrationJob) -> None:
    _create(store)
    point_id = _point(store, job.id, "P1", parameter="length")
    with pytest.raises(EntryRuleError, match="LEN-MM"):
        record_reading(store, actor=ACTOR, point_id=point_id, phase="as_found", value="999")
    accepted = record_reading(
        store, actor=ACTOR, point_id=point_id, phase="as_found", value="10.25"
    )
    assert str(accepted.as_found) == "10.25"
    plain_id = _point(store, job.id, "P2")
    unchecked = record_reading(store, actor=ACTOR, point_id=plain_id, phase="as_found", value="999")
    assert str(unchecked.as_found) == "999"


def test_entry_rule_cli(lab_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["entry-rule", "create", "--actor", "alice", "--code", "LEN-MM"]
    argv += ["--parameter", "length", "--min", "0", "--max", "150", "--unit", "mm"]
    created = cli_json(lab_db, capsys, *argv, "--resolution", "0.01", "--sig-digits", "5")
    assert created["code"] == "LEN-MM"
    check = ["entry-rule", "check", "--parameter", "length", "--unit", "mm"]
    assert cli_json(lab_db, capsys, *check, "--value", "10.25")["ok"] is True
    assert run_cli(lab_db, *check, "--value", "999") == 1
    drain(capsys)
    rows = cli_json(lab_db, capsys, "entry-rule", "list", "--parameter", "length")
    assert [row["code"] for row in rows] == ["LEN-MM"]
