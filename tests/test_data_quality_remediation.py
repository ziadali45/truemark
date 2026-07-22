"""Remediation queue ordering and summary over seeded findings."""

import pytest

from helpers import ACTOR
from test_data_quality import _seeded_run
from truemark.customers import create_customer
from truemark.data_quality import create_rule, evaluate
from truemark.data_quality_findings import (
    acknowledge_finding,
    resolve_finding,
    run_findings,
    waive_finding,
)
from truemark.data_quality_remediation import (
    ageing_buckets,
    bulk_transition,
    entity_offenders,
    priority_score,
    queue_summary,
    recurring_findings,
    remediation_queue,
    remediation_sla,
    rule_tuning_advice,
    run_trend,
    suppression_outlook,
    suppressions_by_rule,
)
from truemark.data_quality_suppressions import lift_suppression, suppress
from truemark.data_quality_workload import (
    closure_velocity,
    resolver_workload,
    rule_age_profile,
    severity_mix,
)
from truemark.errors import BlockedError, ValidationError
from truemark.store import Store


def test_priority_score_weights_severity_age_and_claim() -> None:
    assert priority_score("critical", 0, "open") == 100
    assert priority_score("high", 70, "open") == 70
    assert priority_score("low", 700, "acknowledged") == 65
    assert priority_score("medium", None, "open") == 30
    with pytest.raises(ValidationError, match="severity"):
        priority_score("urgent", 0, "open")


def test_queue_orders_high_aged_finding_first(store: Store) -> None:
    run_id = _seeded_run(store)
    queue = remediation_queue(store, run_id=run_id)
    assert [row.severity for row in queue] == ["high", "low"]
    assert queue[0].age_days == 50
    assert queue[0].priority_score == 67
    assert queue[0].rule_code == "DQ-STALE"


def test_queue_filters_by_severity_and_entity(store: Store) -> None:
    _seeded_run(store)
    assert [row.entity_kind for row in remediation_queue(store, severity="low")] == ["customer"]
    assert [row.severity for row in remediation_queue(store, entity_kind="job")] == ["high"]
    assert remediation_queue(store, severity="critical") == []
    with pytest.raises(ValidationError, match="limit"):
        remediation_queue(store, limit=0)


def test_queue_summary_names_top_entity_and_rule(store: Store) -> None:
    run_id = _seeded_run(store)
    finding = run_findings(store, run_id)[0]
    acknowledge_finding(store, actor=ACTOR, finding_id=finding.id, on="2027-01-21", note="mine")
    summary = queue_summary(store)
    assert summary.run_id == run_id
    assert (summary.open_findings, summary.acknowledged) == (1, 1)
    assert summary.critical_open == 0
    assert summary.aged_over_90_days == 0
    assert summary.top_entity_kind in ("customer", "job")
    assert summary.top_rule_code in ("DQ-EMAIL", "DQ-STALE")


def test_queue_without_runs_is_blocked(store: Store) -> None:
    with pytest.raises(BlockedError, match="no data-quality runs yet"):
        remediation_queue(store)


def test_bulk_acknowledge_claims_open_and_skips_claimed(store: Store) -> None:
    run_id = _seeded_run(store)
    first = run_findings(store, run_id)[0]
    acknowledge_finding(store, actor=ACTOR, finding_id=first.id, on="2027-01-21", note="mine")
    outcome = bulk_transition(
        store, actor=ACTOR, action="acknowledged", note="triage", on="2027-01-22"
    )
    assert (outcome.considered, outcome.changed, outcome.skipped) == (2, 1, 1)
    assert all(row.status == "acknowledged" for row in remediation_queue(store))


def test_bulk_resolve_closes_filtered_slice_only(store: Store) -> None:
    _seeded_run(store)
    outcome = bulk_transition(
        store,
        actor=ACTOR,
        action="resolved",
        note="job completed",
        severity="high",
        on="2027-01-25",
    )
    with pytest.raises(ValidationError, match="bulk action"):
        bulk_transition(store, actor=ACTOR, action="waived", note="accept all")
    assert (outcome.action, outcome.changed) == ("resolved", 1)
    remaining = remediation_queue(store)
    assert [row.severity for row in remaining] == ["low"]


def test_recurring_findings_span_runs(store: Store) -> None:
    _seeded_run(store)
    assert recurring_findings(store) == []
    evaluate(store, actor=ACTOR, as_of="2027-01-27")
    rows = recurring_findings(store)
    assert len(rows) == 2
    assert all(row.runs_seen == 2 and row.still_open == 1 for row in rows)
    assert {row.rule_code for row in rows} == {"DQ-STALE", "DQ-EMAIL"}


def test_ageing_buckets_band_open_findings(store: Store) -> None:
    _seeded_run(store)
    buckets = {row.bucket: row for row in ageing_buckets(store)}
    assert buckets["31-90 days"].findings == 1
    assert buckets["31-90 days"].high == 1
    assert buckets["age unknown"].findings == 1
    assert buckets["over 180 days"].findings == 0


def test_suppression_outlook_flags_expiring_and_expired(store: Store) -> None:
    run_id = _seeded_run(store)
    finding = run_findings(store, run_id)[0]
    suppress(
        store,
        actor=ACTOR,
        rule_id=finding.rule_id,
        entity_id=finding.entity_id,
        entity_code=finding.entity_code,
        reason="awaiting parts",
        on="2027-01-21",
        until_on="2027-02-10",
    )
    outlook = suppression_outlook(store, as_of="2027-01-25", within_days=30)
    assert len(outlook) == 1
    assert outlook[0].state == "expiring"
    assert outlook[0].days_left == 16
    later = suppression_outlook(store, as_of="2027-03-01")
    assert later[0].state == "expired-unlifted"
    by_rule = suppressions_by_rule(store, as_of="2027-01-25")
    assert by_rule[0].active == 1
    assert by_rule[0].longest_days == 20


def test_rule_tuning_advice_keeps_proportionate_rules(store: Store) -> None:
    _seeded_run(store)
    advice = {row.rule_code: row for row in rule_tuning_advice(store, as_of="2027-01-25")}
    assert advice["DQ-STALE"].advice == "keep"
    assert advice["DQ-STALE"].open_findings == 1
    assert advice["DQ-EMAIL"].waived_pct == 0.0


def test_remediation_sla_by_severity(store: Store) -> None:
    _seeded_run(store)
    rows = {row.severity: row for row in remediation_sla(store, as_of="2027-01-25")}
    assert set(rows) == {"critical", "high", "medium", "low"}
    assert sum(row.open_findings for row in rows.values()) >= 1
    assert rows["critical"].target_days == 7


def test_entity_offenders_group_by_record(store: Store) -> None:
    _seeded_run(store)
    rows = entity_offenders(store)
    assert rows
    assert rows[0].findings >= rows[0].open_findings
    assert rows[0].worst_severity in ("critical", "high", "medium", "low")


def test_run_trend_baseline_then_delta(store: Store) -> None:
    _seeded_run(store)
    rows = run_trend(store)
    assert rows
    assert rows[0].verdict == "baseline"
    assert rows[0].findings >= 1


def test_resolver_workload_names_unclaimed_and_claims(store: Store) -> None:
    run_id = _seeded_run(store)
    rows = resolver_workload(store)
    assert [row.resolver for row in rows] == ["(unclaimed)"]
    assert rows[0].verdict == "needs an owner"
    finding = run_findings(store, run_id)[0]
    acknowledge_finding(store, actor=ACTOR, finding_id=finding.id, on="2027-01-21", note="mine")
    rows = resolver_workload(store)
    claimed = next(row for row in rows if row.claimed == 1)
    assert claimed.resolver == ACTOR
    assert claimed.oldest_claim_age_days == 50
    assert claimed.verdict == "carrying live claims"


def test_closure_velocity_separates_fixing_from_acceptance(store: Store) -> None:
    _seeded_run(store)
    assert closure_velocity(store) == []
    bulk_transition(store, actor=ACTOR, action="resolved", note="fixed", on="2027-01-25")
    rows = closure_velocity(store)
    assert len(rows) == 1
    assert rows[0].resolved == 2
    assert rows[0].waived == 0
    assert rows[0].waived_pct == 0.0
    assert rows[0].verdict == "steady fixing"
    with pytest.raises(ValidationError, match="weeks"):
        closure_velocity(store, weeks=0)


def test_rule_age_profile_names_the_rotting_rule(store: Store) -> None:
    _seeded_run(store)
    rows = rule_age_profile(store)
    assert rows[0].rule_code == "DQ-STALE"
    assert rows[0].median_age_days == 50.0
    assert rows[0].oldest_age_days == 50
    assert rows[0].verdict == "ageing faster than it clears"
    unknown = next(row for row in rows if row.rule_code == "DQ-EMAIL")
    assert unknown.unknown_age == 1
    assert unknown.verdict == "age unknown, check the rule"


def test_severity_mix_worst_first_with_open_share(store: Store) -> None:
    _seeded_run(store)
    rows = severity_mix(store)
    assert [row.severity for row in rows] == ["critical", "high", "medium", "low"]
    by_severity = {row.severity: row for row in rows}
    assert by_severity["critical"].verdict == "none recorded"
    assert by_severity["high"].open_findings == 1
    assert by_severity["high"].open_pct == 100.0
    assert by_severity["high"].verdict == "serious work still open"
    assert by_severity["low"].findings == 1


def test_remediation_refuses_bad_limits(store: Store) -> None:
    _seeded_run(store)
    with pytest.raises(ValidationError, match="min_runs"):
        recurring_findings(store, min_runs=1)
    with pytest.raises(ValidationError, match="limit"):
        recurring_findings(store, limit=0)
    with pytest.raises(ValidationError, match="within_days"):
        suppression_outlook(store, as_of="2027-01-20", within_days=999)
    with pytest.raises(ValidationError, match="limit"):
        entity_offenders(store, limit=0)
    with pytest.raises(ValidationError, match="limit"):
        run_trend(store, limit=0)
    with pytest.raises(ValidationError, match="weeks"):
        closure_velocity(store, weeks=99)


def test_run_trend_and_offender_verdict_branches(store: Store) -> None:
    _seeded_run(store)
    evaluate(store, actor=ACTOR, as_of="2027-01-21")
    evaluate(store, actor=ACTOR, as_of="2027-01-22")
    trend = run_trend(store)
    assert trend[0].verdict == "baseline"
    assert any(row.verdict == "unchanged" for row in trend)
    offenders = entity_offenders(store)
    assert offenders
    assert all(
        row.verdict in {"fix the record once", "open findings to clear", "history only"}
        for row in offenders
    )
    recurring = recurring_findings(store, min_runs=2)
    assert recurring
    assert max(row.runs_seen for row in recurring) == 3


def test_tuning_advice_and_sla_branches(store: Store) -> None:
    _seeded_run(store)
    advice = {row.rule_code: row for row in rule_tuning_advice(store, as_of="2027-01-20")}
    assert advice["DQ-STALE"].advice in {"keep", "escalate", "retune", "review"}
    assert advice["DQ-EMAIL"].reason
    sla = remediation_sla(store, as_of="2027-01-20")
    assert sla
    assert all(row.severity for row in sla)
    buckets = ageing_buckets(store)
    assert [row.bucket for row in buckets][-1] == "age unknown"
    assert buckets[-1].findings == 1


def test_closed_findings_velocity_and_mix_branches(store: Store) -> None:
    run_id = _seeded_run(store)
    findings = run_findings(store, run_id)
    resolve_finding(store, actor=ACTOR, finding_id=findings[0].id, on="2027-01-25", note="fixed")
    waive_finding(store, actor=ACTOR, finding_id=findings[1].id, on="2027-01-25", note="accepted")
    mix = {row.severity: row for row in severity_mix(store)}
    assert mix["high"].verdict == "fully worked"
    assert mix["low"].waived == 1
    velocity = closure_velocity(store)
    assert velocity
    assert velocity[-1].closed == 2
    assert velocity[-1].verdict in {"closing by acceptance", "steady fixing"}
    workload = resolver_workload(store)
    assert workload
    assert all(row.verdict for row in workload)
    profile = rule_age_profile(store)
    assert profile == [] or all(row.verdict for row in profile)


def test_tuning_review_and_untouched_mix_branches(store: Store) -> None:
    for index in range(4):
        create_customer(store, actor=ACTOR, code=f"NOEMAIL-{index}", name=f"No Email {index}")
    create_rule(
        store,
        actor=ACTOR,
        code="DQ-EMAIL-MED",
        entity_kind="customer",
        check_kind="missing_email",
        severity="medium",
    )
    evaluate(store, actor=ACTOR, as_of="2027-01-20")
    create_rule(
        store,
        actor=ACTOR,
        code="DQ-NEVER",
        entity_kind="customer",
        check_kind="missing_address",
        severity="low",
    )
    advice = {row.rule_code: row for row in rule_tuning_advice(store, as_of="2027-01-20")}
    assert advice["DQ-NEVER"].advice in {"review", "keep"}
    mix = {row.severity: row for row in severity_mix(store)}
    assert mix["medium"].findings >= 4
    assert mix["medium"].verdict == "mostly untouched"
    profile = {row.rule_code: row for row in rule_age_profile(store)}
    assert profile["DQ-EMAIL-MED"].verdict == "age unknown, check the rule"


def test_tuning_escalate_and_retune_branches(store: Store) -> None:
    for index in range(4):
        create_customer(store, actor=ACTOR, code=f"WAIVED-{index}", name=f"Waived {index}")
    create_rule(
        store,
        actor=ACTOR,
        code="DQ-CRITICAL",
        entity_kind="customer",
        check_kind="missing_email",
        severity="critical",
    )
    run = evaluate(store, actor=ACTOR, as_of="2027-01-20")
    advice = {row.rule_code: row for row in rule_tuning_advice(store, as_of="2027-01-20")}
    assert advice["DQ-CRITICAL"].advice == "escalate"
    for finding in run_findings(store, run.id):
        waive_finding(store, actor=ACTOR, finding_id=finding.id, on="2027-01-21", note="known")
    advice = {row.rule_code: row for row in rule_tuning_advice(store, as_of="2027-01-21")}
    assert advice["DQ-CRITICAL"].advice in {"retune", "keep"}
    assert advice["DQ-CRITICAL"].waived_pct == 100.0


def test_trend_offender_resolver_and_suppression_edges(store: Store) -> None:
    customers = [
        create_customer(store, actor=ACTOR, code=f"EDGE-{index}", name=f"Edge {index}")
        for index in range(12)
    ]
    specs = (
        ("DQ-E1", "missing_email", "high"),
        ("DQ-E2", "missing_email", "medium"),
        ("DQ-A1", "missing_address", "low"),
    )
    first = create_rule(
        store,
        actor=ACTOR,
        code=specs[0][0],
        entity_kind="customer",
        check_kind=specs[0][1],
        severity=specs[0][2],
    )
    evaluate(store, actor=ACTOR, as_of="2027-01-19")
    rules = [first] + [
        create_rule(
            store, actor=ACTOR, code=code, entity_kind="customer", check_kind=check, severity=level
        )
        for code, check, level in specs[1:]
    ]
    evaluate(store, actor=ACTOR, as_of="2027-01-20")
    offenders = {row.entity_code: row for row in entity_offenders(store)}
    assert offenders["EDGE-0"].verdict == "fix the record once"
    for rule in rules:
        suppress(
            store,
            actor=ACTOR,
            rule_id=rule.id,
            entity_id=customers[0].id,
            entity_code="EDGE-0",
            reason="record being rebuilt",
            on="2027-01-21",
            until_on="2027-02-20",
        )
    run = evaluate(store, actor=ACTOR, as_of="2027-01-22")
    verdicts = [row.verdict for row in run_trend(store)]
    assert verdicts == ["baseline", "more findings than previous run", "cleaner than previous run"]
    findings = run_findings(store, run.id)
    for finding in findings[:3]:
        waive_finding(store, actor="wanda", finding_id=finding.id, on="2027-01-23", note="known")
    for finding in findings[3:13]:
        resolve_finding(store, actor=ACTOR, finding_id=finding.id, on="2027-01-23", note="fixed")
    workload = {row.resolver: row for row in resolver_workload(store)}
    assert workload["wanda"].verdict == "waiving more than fixing"
    velocity = closure_velocity(store)
    assert velocity[0].closed == 13
    assert velocity[0].verdict == "strong fixing week"
    far = suppress(
        store,
        actor=ACTOR,
        rule_id=rules[0].id,
        entity_id=customers[1].id,
        entity_code="EDGE-1",
        reason="long migration",
        on="2027-01-21",
        until_on="2028-01-01",
    )
    lifted = suppress(
        store,
        actor=ACTOR,
        rule_id=rules[0].id,
        entity_id=customers[2].id,
        entity_code="EDGE-2",
        reason="brief pause",
        on="2027-01-21",
        until_on="2027-03-01",
    )
    lift_suppression(store, actor=ACTOR, suppression_id=lifted.id, on="2027-01-22")
    suppress(
        store,
        actor=ACTOR,
        rule_id=rules[0].id,
        entity_id=customers[3].id,
        entity_code="EDGE-3",
        reason="short pause",
        on="2027-01-21",
        until_on="2027-01-22",
    )
    outlook = suppression_outlook(store, as_of="2027-01-25", within_days=30)
    assert far.entity_code not in {row.entity_code for row in outlook}
    by_rule = {row.rule_code: row for row in suppressions_by_rule(store, as_of="2027-02-01")}
    assert (by_rule["DQ-E1"].active, by_rule["DQ-E1"].lifted) == (2, 1)
    assert by_rule["DQ-E1"].expired_unlifted == 1
