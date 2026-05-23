"""Data-quality check catalogue and rule creation."""

from datetime import date, timedelta

import pytest

from helpers import ACTOR, make_customer, make_instrument, make_job
from truemark.customers import create_customer
from truemark.data_quality import (
    DataQualityRule,
    create_rule,
    evaluate,
    get_rule,
    get_rule_by_code,
    get_run,
    latest_run,
    list_rules,
    list_runs,
    preview_rule,
    retune_rule,
    set_rule_active,
)
from truemark.data_quality_checks import CHECKS, entity_kinds, find_check, run_check
from truemark.data_quality_findings import (
    acknowledge_finding,
    get_finding,
    resolve_finding,
    run_findings,
    waive_finding,
)
from truemark.data_quality_pack import DEFAULT_RULES, install_default_rules
from truemark.data_quality_suppressions import (
    get_suppression,
    lift_suppression,
    list_suppressions,
    suppress,
)
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.store import Store

AS_OF = date(2027, 1, 20)


def _candidates(store: Store, entity: str, check: str, threshold: int = 0) -> list:
    spec = find_check(entity, check)
    return run_check(store, spec, as_of=AS_OF, threshold_days=threshold)


def make_rule(store: Store, code: str = "DQ-STALE", **overrides: object) -> DataQualityRule:
    """One stale-job rule; overrides bend a single field per test."""
    fields: dict[str, object] = {
        "entity_kind": "job",
        "check_kind": "stale_open",
        "severity": "high",
        "threshold_days": 30,
    }
    fields.update(overrides)
    return create_rule(store, actor=ACTOR, code=code, **fields)  # type: ignore[arg-type]


def make_email_rule(store: Store) -> DataQualityRule:
    """The low-severity customer-email rule several tests seed."""
    return make_rule(
        store,
        "DQ-EMAIL",
        entity_kind="customer",
        check_kind="missing_email",
        severity="low",
        threshold_days=0,
    )


def test_catalogue_covers_six_entity_kinds_with_unique_pairs() -> None:
    pairs = [(spec.entity_kind, spec.check_kind) for spec in CHECKS]
    assert len(pairs) == len(set(pairs)) == 16
    assert entity_kinds() == ("customer", "instrument", "job", "invoice", "standard", "technician")
    assert all(spec.description for spec in CHECKS)


def test_unknown_check_names_the_catalogue() -> None:
    with pytest.raises(ValidationError, match="unknown data-quality check"):
        find_check("customer", "missing_phone")
    with pytest.raises(ValidationError, match=r"job\.stale_open"):
        find_check("job", "vanished")


def test_customer_contact_checks(store: Store) -> None:
    create_customer(store, actor=ACTOR, code="NOEMAIL", name="No Email Ltd")
    make_customer(store, code="REACHABLE")
    missing_email = _candidates(store, "customer", "missing_email")
    assert [(row.entity_code, row.age_days) for row in missing_email] == [("NOEMAIL", None)]
    assert missing_email[0].detail == "customer NOEMAIL has no email address"
    missing_address = _candidates(store, "customer", "missing_address")
    assert [row.entity_code for row in missing_address] == ["NOEMAIL", "REACHABLE"]


def test_instrument_due_check_respects_threshold_boundary(store: Store) -> None:
    instrument = make_instrument(store, make_customer(store).id)
    assert instrument.next_due_on is not None
    due = instrument.next_due_on
    spec = find_check("instrument", "overdue_calibration")
    assert run_check(store, spec, as_of=due, threshold_days=0) == []
    ten_late = run_check(store, spec, as_of=due + timedelta(days=10), threshold_days=9)
    assert [(row.entity_code, row.age_days) for row in ten_late] == [("CAL-1", 10)]
    assert ten_late[0].detail.startswith("instrument CAL-1 was due ")
    assert run_check(store, spec, as_of=due + timedelta(days=10), threshold_days=10) == []


def test_job_age_checks_measure_from_received_and_promised(store: Store) -> None:
    make_job(store)
    stale = _candidates(store, "job", "stale_open", threshold=30)
    assert [(row.entity_code, row.age_days) for row in stale] == [("JOB-1", 50)]
    assert _candidates(store, "job", "stale_open", threshold=50) == []
    past = _candidates(store, "job", "past_promised", threshold=30)
    assert [(row.entity_code, row.age_days) for row in past] == [("JOB-1", 36)]
    assert _candidates(store, "job", "unassigned_open") == []
    assert _candidates(store, "job", "missing_promised") == []


def test_create_rule_normalises_and_reads_back(store: Store) -> None:
    rule = make_rule(store, severity="HIGH", created_on="2027-01-05", note="weekly review")
    assert rule.severity == "high" and rule.active is True
    assert rule.created_on == date(2027, 1, 5) and rule.created_by == ACTOR
    assert get_rule(store, rule.id) == rule
    assert get_rule_by_code(store, "DQ-STALE") == rule
    with pytest.raises(NotFoundError, match="data quality rule not found"):
        get_rule(store, 999)


def test_create_rule_refuses_bad_bindings(store: Store) -> None:
    with pytest.raises(ValidationError, match="takes no threshold"):
        make_rule(store, "DQ-EMAIL", entity_kind="customer", check_kind="missing_email")
    with pytest.raises(ValidationError, match="between 0 and 3650"):
        make_rule(store, "DQ-OLD", threshold_days=4000)
    with pytest.raises(ValidationError, match="severity must be one of"):
        make_rule(store, "DQ-SEV", severity="urgent")
    with pytest.raises(ValidationError, match="threshold_days must be an integer"):
        make_rule(store, "DQ-BOOL", threshold_days=True)


def test_duplicate_binding_and_code_conflict(store: Store) -> None:
    make_rule(store)
    with pytest.raises(ConflictError, match=r"already binds job\.stale_open"):
        make_rule(store, "DQ-STALE-2")
    with pytest.raises(ConflictError, match="code already exists"):
        make_rule(store, check_kind="past_promised")
    critical = make_rule(store, "DQ-STALE-CRIT", severity="critical")
    assert critical.severity == "critical" and critical.threshold_days == 30


def test_list_rules_filters_by_entity_severity_and_active(store: Store) -> None:
    make_rule(store)
    quiet = make_email_rule(store)
    set_rule_active(store, actor=ACTOR, rule_id=quiet.id, active=False)
    assert [rule.code for rule in list_rules(store)] == ["DQ-EMAIL", "DQ-STALE"]
    assert [rule.code for rule in list_rules(store, entity_kind="job")] == ["DQ-STALE"]
    assert [rule.code for rule in list_rules(store, severity="LOW")] == ["DQ-EMAIL"]
    assert [rule.code for rule in list_rules(store, active_only=True)] == ["DQ-STALE"]
    with pytest.raises(ValidationError, match="severity must be one of"):
        list_rules(store, severity="urgent")


def test_set_rule_active_refuses_no_op_flip(store: Store) -> None:
    rule = make_rule(store)
    with pytest.raises(ConflictError, match="already active"):
        set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=True)
    off = set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=False)
    assert off.active is False
    with pytest.raises(ConflictError, match="already inactive"):
        set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=False)
    back = set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=True)
    assert back.active is True


def test_retune_rule_moves_threshold_and_refuses_clashes(store: Store) -> None:
    rule = make_rule(store)
    make_rule(store, "DQ-STALE-60", threshold_days=60)
    with pytest.raises(ConflictError, match="is unchanged"):
        retune_rule(store, actor=ACTOR, rule_id=rule.id)
    with pytest.raises(ConflictError, match="already holds that binding"):
        retune_rule(store, actor=ACTOR, rule_id=rule.id, threshold_days=60)
    moved = retune_rule(
        store,
        actor=ACTOR,
        rule_id=rule.id,
        severity="critical",
        threshold_days=14,
        note="tightened after review",
    )
    assert (moved.severity, moved.threshold_days) == ("critical", 14)
    assert moved.note == "tightened after review"
    assert moved.entity_kind == "job" and moved.check_kind == "stale_open"
    noted = retune_rule(store, actor=ACTOR, rule_id=rule.id, note="owner: quality lead")
    assert noted.note == "owner: quality lead" and noted.threshold_days == 14
    with pytest.raises(ValidationError, match="severity must be one of"):
        retune_rule(store, actor=ACTOR, rule_id=rule.id, severity="urgent")


def test_preview_rule_flags_without_storing(store: Store) -> None:
    make_job(store)
    rule = make_rule(store)
    flagged = preview_rule(store, rule.id, as_of="2027-01-20")
    assert [(row.entity_code, row.age_days) for row in flagged] == [("JOB-1", 50)]
    assert flagged[0].detail == "job JOB-1 open since 2026-12-01"
    assert flagged[0].entity_kind == "job" and flagged[0].entity_id == 1
    assert preview_rule(store, rule.id, as_of="2026-12-20") == []
    with pytest.raises(NotFoundError, match="data quality rule not found"):
        preview_rule(store, 999, as_of="2027-01-20")


def test_evaluate_stores_one_snapshot_across_rules(store: Store) -> None:
    make_job(store)
    create_customer(store, actor=ACTOR, code="NOEMAIL", name="No Email Ltd")
    make_rule(store)
    make_email_rule(store)
    run = evaluate(store, actor=ACTOR, as_of="2027-01-20", note="weekly sweep")
    assert run.rules_evaluated == 2 and run.findings_count == 2
    assert run.as_of == date(2027, 1, 20) and run.run_on == date(2027, 1, 20)
    assert run.run_by == ACTOR and run.suppressed_count == 0
    assert get_run(store, run.id) == run
    assert latest_run(store) == run
    assert [item.id for item in list_runs(store)] == [run.id]
    second = evaluate(store, actor=ACTOR, as_of="2027-01-27")
    assert [item.id for item in list_runs(store)] == [second.id, run.id]
    assert [item.id for item in list_runs(store, limit=1)] == [second.id]
    assert latest_run(store) == second
    assert second.findings_count == 2 and second.note == ""
    with pytest.raises(NotFoundError, match="data quality run not found"):
        get_run(store, 999)


def test_evaluate_refuses_empty_rule_set_and_backdating(store: Store) -> None:
    assert latest_run(store) is None
    with pytest.raises(BlockedError, match="no active data-quality rules"):
        evaluate(store, actor=ACTOR, as_of="2027-01-20")
    rule = make_rule(store)
    set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=False)
    with pytest.raises(BlockedError, match="no active data-quality rules"):
        evaluate(store, actor=ACTOR, as_of="2027-01-20")
    set_rule_active(store, actor=ACTOR, rule_id=rule.id, active=True)
    with pytest.raises(ValidationError, match="run_on must not precede as_of"):
        evaluate(store, actor=ACTOR, as_of="2027-01-20", run_on="2027-01-19")
    clean = evaluate(store, actor=ACTOR, as_of="2026-12-20")
    assert clean.findings_count == 0 and clean.rules_evaluated == 1


def _seeded_run(store: Store) -> int:
    make_job(store)
    create_customer(store, actor=ACTOR, code="NOEMAIL", name="No Email Ltd")
    make_rule(store)
    make_email_rule(store)
    return evaluate(store, actor=ACTOR, as_of="2027-01-20").id


def test_run_findings_order_worst_first_and_filter(store: Store) -> None:
    run_id = _seeded_run(store)
    findings = run_findings(store, run_id)
    assert [(row.severity, row.entity_code) for row in findings] == [
        ("high", "JOB-1"),
        ("low", "NOEMAIL"),
    ]
    assert findings[0].status == "open" and findings[0].age_days == 50
    assert findings[0].detail == "job JOB-1 open since 2026-12-01"
    assert findings[1].detail == "customer NOEMAIL has no email address"
    assert findings[1].age_days is None and findings[1].entity_kind == "customer"
    assert [row.entity_code for row in run_findings(store, run_id, severity="low")] == ["NOEMAIL"]
    assert run_findings(store, run_id, status="resolved") == []
    with pytest.raises(ValidationError, match="unknown data quality finding status"):
        run_findings(store, run_id, status="pending")
    with pytest.raises(NotFoundError, match="data quality run not found"):
        run_findings(store, 999)


def test_finding_lifecycle_acknowledge_then_resolve(store: Store) -> None:
    finding = run_findings(store, _seeded_run(store))[0]
    claim = dict(actor=ACTOR, finding_id=finding.id, on="2027-01-21", note="chasing bench")
    claimed = acknowledge_finding(store, **claim)
    assert claimed.status == "acknowledged" and claimed.resolved_on is None
    assert claimed.resolved_by == ACTOR and claimed.resolution_note == "chasing bench"
    with pytest.raises(ConflictError, match="already acknowledged"):
        acknowledge_finding(store, actor=ACTOR, finding_id=finding.id, note="again")
    done = resolve_finding(store, actor=ACTOR, finding_id=finding.id, on="2027-01-25", note="fixed")
    assert done.status == "resolved" and done.resolved_on == date(2027, 1, 25)
    assert get_finding(store, finding.id) == done
    with pytest.raises(BlockedError, match="already resolved"):
        waive_finding(store, actor=ACTOR, finding_id=finding.id, note="too late")


def test_suppression_skips_candidate_and_counts_it(store: Store) -> None:
    run_id = _seeded_run(store)
    assert run_id == 1
    email_rule = get_rule_by_code(store, "DQ-EMAIL")
    customer = run_findings(store, run_id, severity="low")[0]
    suppression = suppress(
        store,
        actor=ACTOR,
        rule_id=email_rule.id,
        entity_id=customer.entity_id,
        entity_code="NOEMAIL",
        reason="customer declined email",
        on="2027-01-21",
        until_on="2027-03-31",
    )
    assert suppression.lifted_on is None
    assert get_suppression(store, suppression.id) == suppression
    second = evaluate(store, actor=ACTOR, as_of="2027-02-01")
    assert second.findings_count == 1 and second.suppressed_count == 1
    assert [row.entity_code for row in run_findings(store, second.id)] == ["JOB-1"]
    expired = evaluate(store, actor=ACTOR, as_of="2027-04-15")
    assert expired.findings_count == 2 and expired.suppressed_count == 0


def test_suppression_conflicts_expiry_and_lift(store: Store) -> None:
    _seeded_run(store)
    email_rule = get_rule_by_code(store, "DQ-EMAIL")
    fields = dict(
        actor=ACTOR,
        rule_id=email_rule.id,
        entity_id=2,
        entity_code="NOEMAIL",
        reason="declined",
        on="2027-01-21",
        until_on="2027-03-31",
    )
    suppression = suppress(store, **fields)  # type: ignore[arg-type]
    with pytest.raises(ConflictError, match="already suppressed"):
        suppress(store, **fields)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="until_on must not precede"):
        suppress(store, **{**fields, "entity_id": 9, "until_on": "2027-01-01"})  # type: ignore[arg-type]
    active = list_suppressions(store, active_as_of="2027-02-01")
    assert [row.id for row in active] == [suppression.id]
    assert list_suppressions(store, active_as_of="2027-05-01") == []
    assert list_suppressions(store, rule_id=email_rule.id)[0].id == suppression.id
    lifted = lift_suppression(store, actor=ACTOR, suppression_id=suppression.id, on="2027-02-10")
    assert lifted.lifted_by == ACTOR and lifted.lifted_on == date(2027, 2, 10)
    with pytest.raises(BlockedError, match="already lifted"):
        lift_suppression(store, actor=ACTOR, suppression_id=suppression.id)
    again = evaluate(store, actor=ACTOR, as_of="2027-02-15")
    assert again.suppressed_count == 0 and again.findings_count == 2


def test_default_rule_pack_installs_once(store: Store) -> None:
    result = install_default_rules(store, actor=ACTOR, on="2027-01-05")
    assert result.created == len(DEFAULT_RULES) == 11 and result.skipped == 0
    assert result.rule_codes[0] == "DQ-CUST-EMAIL"
    again = install_default_rules(store, actor=ACTOR, on="2027-01-06")
    assert again.created == 0 and again.skipped == 11 and again.rule_codes == ()
    rules = list_rules(store, active_only=True)
    assert len(rules) == 11
    expired = get_rule_by_code(store, "DQ-STD-EXPIRED")
    assert expired.severity == "critical" and expired.entity_kind == "standard"


def test_default_pack_respects_existing_binding(store: Store) -> None:
    create_rule(
        store,
        actor=ACTOR,
        code="MY-STALE",
        entity_kind="job",
        check_kind="stale_open",
        severity="medium",
        threshold_days=30,
    )
    result = install_default_rules(store, actor=ACTOR)
    assert result.created == 10 and result.skipped == 1
    assert "DQ-JOB-STALE" not in result.rule_codes
    run = evaluate(store, actor=ACTOR, as_of="2027-01-20")
    assert run.rules_evaluated == 11
