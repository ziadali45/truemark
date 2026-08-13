"""Guides cover the branch, PT and quality-system command groups."""

import re
from pathlib import Path

from test_cli_surface import leaf_commands
from truemark.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]


def _guide(name: str) -> str:
    return (ROOT / "docs" / name).read_text(encoding="utf-8")


def _leaves(prefix: str) -> list[str]:
    return [leaf for leaf in leaf_commands(build_parser()) if leaf.startswith(prefix)]


def _chapter_commands(chapter: str, expected: set[str], *, min_lines: int = 0) -> None:
    """A handbook chapter names its commands, and every one exists."""
    body = _guide("handbook.md").split(f"## {chapter}", 1)[1]
    named = re.findall(r"`([a-z][a-z-]* [a-z][a-z-]*)`", body)
    assert expected <= set(named), expected - set(named)
    leaves = set(leaf_commands(build_parser()))
    for command in named:
        assert command in leaves, command
    assert len(body.splitlines()) >= min_lines


def test_branch_guide_covers_branch_and_transfer_commands() -> None:
    text = _guide("branches.md")
    for leaf in _leaves("branch ") + _leaves("transfer "):
        assert leaf in text, leaf
    assert "UNSCOPED" in text
    assert "in transit" in text
    assert "custody transfer event" in text


def test_proficiency_guide_covers_pt_commands() -> None:
    text = _guide("proficiency.md")
    for leaf in _leaves("pt "):
        assert leaf in text, leaf
    assert "ISO 13528" in text
    assert "z-score" in text
    assert "En number" in text
    assert "median absolute" in text
    assert "sigma_pt" in text


def test_quality_guide_covers_audit_capa_document_commands() -> None:
    text = _guide("quality-system.md")
    groups = ("internal-audit ", "capa ", "document ", "complaint ", "method-validation ")
    for prefix in groups:
        for leaf in _leaves(prefix):
            assert leaf in text, leaf
    assert "open major findings cannot complete" in text
    assert "owner cannot verify their own action" in text
    assert "never by its own author" in text
    assert "next\nreview date" in text or "next review" in text


def test_quality_guide_covers_people_commands() -> None:
    text = _guide("quality-system.md")
    groups = ("certification ", "training ", "authorization ")
    for prefix in groups:
        for leaf in _leaves(prefix):
            assert leaf in text, leaf
    assert "expired,\nsuspended and revoked authorizations block" in text
    assert "nobody is authorized" in text
    assert "courses and hours per technician" in text


def test_operations_guide_covers_operations_commands() -> None:
    text = _guide("operations.md")
    groups = (
        "notification ",
        "snapshot ",
        "currency ",
        "subcontract ",
        "sla ",
        "retention ",
        "activity ",
        "portal ",
    )
    for prefix in groups:
        for leaf in _leaves(prefix):
            assert leaf in text, leaf
    assert "nothing is sent directly" in text
    assert "A missing rate is refused" in text
    assert "it never deletes" in text


def test_command_reference_links_new_guides() -> None:
    text = _guide("commands.md")
    assert "`docs/branches.md`" in text
    assert "`docs/proficiency.md`" in text
    assert "`docs/quality-system.md`" in text
    for name in ("branches.md", "proficiency.md", "quality-system.md"):
        assert (ROOT / "docs" / name).is_file()
        assert len(_guide(name).splitlines()) >= 25


def test_handbook_commands_all_exist() -> None:
    text = _guide("handbook.md")
    leaves = set(leaf_commands(build_parser()))
    named = re.findall(r"`([a-z][a-z-]* [a-z][a-z-]*)`", text)
    assert len(named) >= 20
    for command in named:
        assert command in leaves, command
    assert "60 days" in text and "three" in text


def test_handbook_chapter_two_structure() -> None:
    text = _guide("handbook.md")
    chapter = text.split("## Chapter 2", 1)
    assert len(chapter) == 2, "handbook chapter 2 heading missing"
    body = chapter[1]
    for phrase in (
        "scheduling",
        "competency cover",
        "certificate lookup",
        "uncertainty review",
    ):
        assert phrase in text, phrase
    assert len(body.splitlines()) >= 40


def test_handbook_chapter_two_commands_named() -> None:
    expected = {
        "schedule optimise",
        "schedule moves",
        "schedule unassigned",
        "schedule workload",
        "schedule risk",
        "schedule escalation",
        "competency cliffs",
        "competency renewals",
        "competency gaps",
        "competency record",
        "certificate verify",
        "certificate public-lookup",
        "certificate verification-summary",
        "report budget-sensitivity",
    }
    _chapter_commands("Chapter 2", expected)


def test_handbook_chapter_two_guidance_pinned() -> None:
    text = _guide("handbook.md")
    body = text.split("## Chapter 2", 1)[1]
    # The operational claims chapter 2 makes, pinned so a rewrite
    # cannot quietly drop the sole-holder or forgery guidance.
    assert "sole holders first" in body
    assert "below one" in body
    assert "forgery signal" in body
    assert "public-safe" in body
    assert "variance share" in body
    assert "deepest backlog" in body


def test_handbook_chapters_both_present_in_order() -> None:
    text = _guide("handbook.md")
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings[0].startswith("## Collections")
    chapter_two = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 2")
    )
    chapter_three = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 3")
    )
    chapter_four = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 4")
    )
    chapter_five = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 5")
    )
    chapter_six = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 6")
    )
    chapter_seven = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 7")
    )
    chapter_eight = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 8")
    )
    chapter_nine = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 9")
    )
    chapter_ten = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 10")
    )
    chapter_eleven = next(
        index for index, heading in enumerate(headings) if heading.startswith("## Chapter 11")
    )
    assert chapter_two < chapter_three < chapter_four < chapter_five < chapter_six
    assert chapter_six < chapter_seven < chapter_eight < chapter_nine < chapter_ten
    assert chapter_ten < chapter_eleven
    assert chapter_eleven == len(headings) - 1


def test_handbook_named_commands_grew_with_chapter_two() -> None:
    text = _guide("handbook.md")
    named = re.findall(r"`([a-z][a-z-]* [a-z][a-z-]*)`", text)
    # Chapter 1 named at least 20; chapter 2 adds its own surface.
    assert len(named) >= 34
    assert len(set(named)) >= 30
    for command in ("schedule optimise", "competency cliffs", "certificate public-lookup"):
        assert command in named


def test_handbook_intro_names_both_chapters() -> None:
    intro = _guide("handbook.md").split("## Collections", 1)[0]
    assert "chapter 1" in intro
    assert "chapter 2" in intro
    assert "chapter 3" in intro
    assert "chapter 4" in intro
    assert "chapter 5" in intro
    assert "chapter 6" in intro
    assert "pins the handbook" in intro


def test_handbook_chapter_three_commands_named() -> None:
    expected = {
        "sla breach-projection",
        "sla customer-risk",
        "sla forecast-record",
        "sla forecast-accuracy",
        "schedule balance",
        "schedule rebalance-suggestions",
        "schedule rebalance-apply",
        "schedule rebalance-apply-suggested",
        "schedule rebalance-moves",
        "asset replacement-scores",
        "asset replacement-schedule",
        "asset replacement-budget",
        "asset replacement-plan",
        "asset replacement-plan-transition",
    }
    _chapter_commands("Chapter 3", expected, min_lines=40)


def test_handbook_chapter_three_guidance_pinned() -> None:
    body = _guide("handbook.md").split("## Chapter 3", 1)[1]
    # The operational claims chapter 3 makes, pinned so a rewrite
    # cannot quietly drop the guard or single-plan guidance.
    assert "median projection already misses the promise" in body
    assert "crying wolf" in body
    assert "churn" in body
    assert "only one open plan per asset" in body
    assert "freezes the score" in body
    assert "never budgeted twice" in body


def test_handbook_chapter_four_commands_named() -> None:
    expected = {
        "internal-audit finding-recurrence",
        "internal-audit clause-history",
        "internal-audit finding-trend",
        "internal-audit finding-escalate",
        "internal-audit finding-escalations",
        "internal-audit escalation-summary",
        "internal-audit finding-escalation-transition",
        "retention disposition-queue",
        "retention disposition-summary",
        "retention disposition-execute",
        "retention disposition-executions",
        "retention disposition-lines",
        "retention disposition-history",
        "invoice dispute-open",
        "invoice dispute-respond",
        "invoice dispute-resolve",
        "invoice dispute-withdraw",
        "invoice dispute-aging",
        "invoice dispute-summary",
        "invoice dispute-categories",
        "invoice disputes",
    }
    _chapter_commands("Chapter 4", expected, min_lines=40)


def test_handbook_chapter_four_guidance_pinned() -> None:
    body = _guide("handbook.md").split("## Chapter 4", 1)[1]
    # The guards chapter 4 promises, pinned against quiet rewrites.
    assert "repeat-after-closure" in body
    assert "watch-level repeats are" in body
    assert "one open escalation per clause" in body
    assert "skipped and counted, never touched" in body
    assert "dispositioned only once" in body
    assert "no override flag" in body
    assert "never exceed the balance still owing" in body
    assert "61+ bucket" in body


def test_handbook_chapter_five_commands_named() -> None:
    expected = {
        "branch tp-rule-create",
        "branch tp-rules",
        "branch tp-rule-deactivate",
        "branch tp-charge",
        "branch tp-waive",
        "branch tp-settle",
        "branch tp-charges",
        "branch tp-settlement",
        "branch tp-nets",
        "method-validation study-create",
        "method-validation study-observe",
        "method-validation study-observations",
        "method-validation study-assessment",
        "method-validation study-submit",
        "method-validation study-signoff",
        "method-validation studies",
        "method-validation study-summary",
        "backup verify-schedule-create",
        "backup verify-schedules",
        "backup verify-schedule-deactivate",
        "backup drill-record",
        "backup drills",
        "backup verify-due",
        "backup verify-overdue",
        "backup verify-summary",
    }
    _chapter_commands("Chapter 5", expected, min_lines=40)


def test_handbook_chapter_five_guidance_pinned() -> None:
    body = _guide("handbook.md").split("## Chapter 5", 1)[1]
    # The guards chapter 5 promises, pinned against quiet rewrites.
    assert "only one live charge" in body
    assert "overlapping active windows" in body
    assert "net figure to the branch managers" in body
    assert "every\nobservation must sit at or under target" in body
    assert "owner cannot sign off their own study" in body
    assert "approval is refused on a failing verdict" in body
    assert "failed drill never resets it" in body
    assert "never drilled" in body
    assert "hope, not a control" in body


def test_handbook_chapter_six_commands_named() -> None:
    expected = {
        "procedure improvement-open",
        "procedure improvement-progress",
        "procedure improvement-show",
        "procedure improvement-updates",
        "procedure improvement-position",
        "procedure improvement-complete",
        "procedure improvement-abandon",
        "procedure improvements",
        "procedure improvement-overdue",
        "procedure improvement-dominant",
        "procedure improvement-summary",
        "procedure improvement-owners",
        "procedure improvement-stale",
        "certificate guarded-lookup",
        "certificate lookup-sources",
        "certificate lookup-attempts",
        "certificate lookup-reset",
        "certificate lookup-resets",
        "intercomparison open",
        "intercomparison record-result",
        "intercomparison list",
        "intercomparison show",
        "intercomparison results",
        "intercomparison close",
        "intercomparison cancel",
        "intercomparison assessment",
        "intercomparison summary",
        "intercomparison participant-history",
        "intercomparison overdue",
        "intercomparison register-summary",
    }
    _chapter_commands("Chapter 6", expected, min_lines=40)


def test_handbook_chapter_six_guidance_pinned() -> None:
    body = _guide("handbook.md").split("## Chapter 6", 1)[1]
    # The guards chapter 6 promises, pinned against quiet rewrites.
    assert "Only one open improvement\nper procedure" in body
    assert "refused\nwhile the live estimate is above target" in body
    assert "blocked attempts are recorded without extending the window" in body
    assert "never whether the\nnumber exists" in body
    assert "reset clears the window but keeps the history" in body
    assert "second result from the same participant is refused" in body
    assert "at least two participants\nhave reported" in body
    assert "claim problem as much as a measurement problem" in body


def test_handbook_chapter_seven_validity_named() -> None:
    expected = {
        "certificate validity-export",
        "certificate validity-expiring",
        "certificate validity-summary",
        "certificate validity-buckets",
        "certificate validity-csv",
    }
    _chapter_commands("Chapter 7", expected, min_lines=25)
    body = _guide("handbook.md").split("## Chapter 7", 1)[1]
    assert "silently drops a void" in body
    assert "already-late ones" in body
    assert "check the row count it loaded" in body


def test_handbook_chapter_seven_readiness_named() -> None:
    expected = {
        "readiness open",
        "readiness list",
        "readiness show",
        "readiness items",
        "readiness complete",
        "readiness waive",
        "readiness score",
        "readiness blockers",
        "readiness close",
        "readiness cancel",
        "readiness overdue",
        "readiness summary",
        "readiness owners",
        "readiness categories",
    }
    _chapter_commands("Chapter 7", expected, min_lines=50)
    body = _guide("handbook.md").split("## Chapter 7", 1)[1]
    assert "Required items cannot be waived" in body
    assert "counts required items only" in body
    assert "A category that blocks twice is a system problem" in body


def test_handbook_chapter_seven_onboarding_named() -> None:
    expected = {
        "onboarding start",
        "onboarding list",
        "onboarding show",
        "onboarding steps",
        "onboarding complete",
        "onboarding waive",
        "onboarding progress",
        "onboarding finish",
        "onboarding abandon",
        "onboarding overdue",
        "onboarding summary",
        "onboarding history",
    }
    _chapter_commands("Chapter 7", expected, min_lines=75)
    body = _guide("handbook.md").split("## Chapter 7", 1)[1]
    assert "Steps complete\nonly in order" in body
    assert "ready-to-finish" in body
    assert "credit note that stopped the first attempt" in body


def test_handbook_chapter_seven_history_named() -> None:
    expected = {
        "instrument history-stats",
        "instrument history-fleet",
        "instrument history-risk",
        "instrument history-gaps",
        "instrument history-results",
        "instrument history-types",
    }
    _chapter_commands("Chapter 7", expected, min_lines=100)
    body = _guide("handbook.md").split("## Chapter 7", 1)[1]
    assert "worked unproven" in body
    assert "never folded into either" in body
    assert "change policy by type, not\nby anecdote" in body


def test_handbook_chapter_eight_plans_and_depth_named() -> None:
    expected = {
        "payment-plan create",
        "payment-plan pay",
        "payment-plan reschedule",
        "payment-plan cancel",
        "payment-plan show",
        "payment-plan progress",
        "payment-plan installments",
        "payment-plan list",
        "payment-plan overdue",
        "payment-plan summary",
        "training-plan gaps",
        "training-plan open",
        "training-plan complete",
        "training-plan waive",
        "training-plan finish",
        "training-plan cancel",
        "training-plan show",
        "training-plan items",
        "training-plan list",
        "training-plan progress",
        "training-plan overdue",
        "training-plan summary",
        "document section-add",
        "document section-remove",
        "document section-copy",
        "document sections",
        "document diff",
        "document diff-summary",
        "document approval-workload",
        "document approval-aging",
        "document approval-summary",
    }
    _chapter_commands("Chapter 8", expected, min_lines=50)
    body = _guide("handbook.md").split("## Chapter 8", 1)[1]
    assert "remainder\ncents ride on the last one" in body
    assert "expired\ncounts as zero" in body
    assert "sections freeze once approval starts" in body


def test_handbook_chapter_ten_readiness_and_analytics_named() -> None:
    expected = {
        "scope expiry",
        "scope gaps",
        "scope coverage",
        "scope cmc-profile",
        "scope scorecard",
        "scope readiness-totals",
        "scope branch-coverage",
        "scope body-coverage",
        "onboarding bottleneck",
        "onboarding forecast",
        "onboarding funnel",
        "onboarding cycle-times",
        "onboarding owners",
        "onboarding stalled",
        "onboarding cohorts",
        "onboarding step-durations",
        "data-quality queue",
        "data-quality queue-summary",
        "data-quality bulk-acknowledge",
        "data-quality bulk-resolve",
        "data-quality recurring",
        "data-quality ageing",
        "capacity scenario-compare",
        "capacity scenario-weeks",
        "capacity scenario-ranking",
        "capacity portfolio",
        "capacity plan-effectiveness",
        "data-quality suppression-outlook",
        "data-quality suppressions-by-rule",
        "scope assessment-cadence",
        "onboarding owner-forecast",
        "data-quality rule-tuning",
        "capacity winner-flip",
        "scope renewal-plan",
        "onboarding cohort-quality",
        "data-quality remediation-sla",
        "capacity plan-portfolio",
        "scope assessment-outcomes",
        "onboarding waivers",
        "data-quality entity-offenders",
        "capacity headroom",
        "scope certificates",
        "onboarding owner-honesty",
        "data-quality run-trend",
        "capacity peak-weeks",
        "scope assessor-history",
        "onboarding recovery-queue",
        "data-quality resolver-workload",
        "capacity slack",
        "scope validity-timeline",
        "onboarding abandonment",
        "data-quality closure-velocity",
        "capacity lever-dependence",
        "scope parameter-depth",
        "onboarding target-calibration",
        "data-quality rule-age",
        "scope claim-risk",
        "onboarding waiting-age",
        "data-quality severity-mix",
        "capacity backlog-ageing",
        "capacity utilisation-stability",
        "onboarding target-slack",
    }
    _chapter_commands("Chapter 10", expected, min_lines=50)
    body = _guide("handbook.md").split("## Chapter 10", 1)[1]
    assert "must not claim across" in body
    assert "not a late promise" in body
    assert "Waiving in bulk is not offered" in body
    assert "winner on coping, not size" in body
