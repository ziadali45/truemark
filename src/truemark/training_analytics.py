"""Training analytics: providers, outcomes and recency.

The summary counts hours per technician; analytics asks
whether training lands. Provider mix shows dependence on
one course vendor, course outcomes separate teaching that
passes people from attendance that merely records them,
and recency names technicians whose last training is
older than the procedures they follow.
"""

from typing import NamedTuple

from truemark.store import Store
from truemark.training import TrainingRecord, list_training


def _records(store: Store) -> list[TrainingRecord]:
    rows: list[TrainingRecord] = []
    offset = 0
    while True:
        page = list_training(store, limit=500, offset=offset)
        rows.extend(page)
        if len(page) < 500:
            return rows
        offset += 500


class ProviderMix(NamedTuple):
    provider: str
    records: int
    technicians: int
    hours: float
    pass_pct: float | None
    verdict: str


def provider_mix(store: Store) -> list[ProviderMix]:
    """Training volume and pass rate per provider.

    One provider carrying most training is a dependency;
    one whose trainees rarely pass is a purchasing
    question. Blank providers are named, because training
    nobody can attribute cannot be evaluated.
    """
    records = _records(store)
    grouped: dict[str, list[TrainingRecord]] = {}
    for record in records:
        grouped.setdefault(record.provider or "(unrecorded)", []).append(record)
    rows: list[ProviderMix] = []
    for provider, mine in grouped.items():
        graded = [r for r in mine if r.outcome in ("pass", "fail")]
        passed = sum(1 for r in graded if r.outcome == "pass")
        pass_pct = round(100.0 * passed / len(graded), 1) if graded else None
        if provider == "(unrecorded)":
            verdict = "provider not recorded"
        elif pass_pct is not None and pass_pct < 50:
            verdict = "trainees rarely pass"
        elif records and len(mine) * 2 > len(records) and len(grouped) > 1:
            verdict = "one provider carries training"
        elif not graded:
            verdict = "attendance only, never graded"
        else:
            verdict = "ordinary provider"
        rows.append(
            ProviderMix(
                provider=provider,
                records=len(mine),
                technicians=len({r.technician_id for r in mine}),
                hours=round(sum(r.hours for r in mine), 1),
                pass_pct=pass_pct,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.records, row.provider))


class CourseOutcome(NamedTuple):
    course: str
    attempts: int
    passed: int
    failed: int
    attended_only: int
    pass_pct: float | None
    verdict: str


def course_outcomes(store: Store) -> list[CourseOutcome]:
    """Pass and fail pattern per course title.

    A course everyone fails is mislevelled or mistargeted;
    one recorded only as attended, over and over, is
    compliance theatre. Both readings need attempts
    counted beside the rate.
    """
    grouped: dict[str, list[TrainingRecord]] = {}
    for record in _records(store):
        grouped.setdefault(record.course, []).append(record)
    rows: list[CourseOutcome] = []
    for course, mine in grouped.items():
        passed = sum(1 for r in mine if r.outcome == "pass")
        failed = sum(1 for r in mine if r.outcome == "fail")
        attended = sum(1 for r in mine if r.outcome == "attended")
        graded = passed + failed
        pass_pct = round(100.0 * passed / graded, 1) if graded else None
        if graded >= 3 and pass_pct is not None and pass_pct < 50:
            verdict = "course defeats its trainees"
        elif attended and not graded:
            verdict = "attendance only"
        elif failed and passed == 0:
            verdict = "nobody has passed yet"
        else:
            verdict = "ordinary outcomes"
        rows.append(
            CourseOutcome(
                course=course,
                attempts=len(mine),
                passed=passed,
                failed=failed,
                attended_only=attended,
                pass_pct=pass_pct,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (row.pass_pct is None, row.pass_pct or 0, row.course))
