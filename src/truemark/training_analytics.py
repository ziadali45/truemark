"""Training analytics: providers, outcomes and recency.

The summary counts hours per technician; analytics asks
whether training lands. Provider mix shows dependence on
one course vendor, course outcomes separate teaching that
passes people from attendance that merely records them,
and recency names technicians whose last training is
older than the procedures they follow.

Certificate gaps are counted per course rather than per
technician, because missing paperwork usually belongs to
the course administration, not the trainee. Hours
concentration warns when development investment follows
one person while the rest of the bench receives only
token briefings that keep the training matrix green.
"""

from typing import NamedTuple

from truemark.dates import parse_date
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


class TrainingRecency(NamedTuple):
    technician_id: int
    records: int
    latest_on: str
    days_since: int
    hours_last_year: float
    verdict: str


def training_recency(store: Store, *, as_of: str) -> list[TrainingRecency]:
    """How long since each technician last trained.

    Procedures change yearly; a technician whose last
    training predates two revisions is working from
    memory. Hours in the last year sit beside recency so
    a recent one-hour briefing does not mask a drought.
    """
    day = parse_date("as_of", as_of)
    grouped: dict[int, list[TrainingRecord]] = {}
    for record in _records(store):
        grouped.setdefault(record.technician_id, []).append(record)
    rows: list[TrainingRecency] = []
    for technician_id, mine in grouped.items():
        latest = max(r.completed_on for r in mine)
        days_since = (day - latest).days
        recent_hours = round(sum(r.hours for r in mine if (day - r.completed_on).days <= 365), 1)
        if days_since > 730:
            verdict = "untrained for two years"
        elif days_since > 365:
            verdict = "training overdue"
        elif recent_hours < 4:
            verdict = "token training only"
        else:
            verdict = "currently trained"
        rows.append(
            TrainingRecency(
                technician_id=technician_id,
                records=len(mine),
                latest_on=latest.isoformat(),
                days_since=days_since,
                hours_last_year=recent_hours,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.days_since, row.technician_id))


class CertificateGap(NamedTuple):
    course: str
    passed: int
    missing_certificate_ref: int
    complete_pct: float | None
    verdict: str


def certificate_gaps(store: Store) -> list[CertificateGap]:
    """Passed training with no certificate reference recorded.

    A pass without a certificate reference cannot be shown
    to an assessor, so the training may as well not have
    happened at audit time. Gaps group by course because
    the fix is usually one provider's paperwork habit.
    """
    grouped: dict[str, list[TrainingRecord]] = {}
    for record in _records(store):
        if record.outcome == "pass":
            grouped.setdefault(record.course, []).append(record)
    rows: list[CertificateGap] = []
    for course, mine in grouped.items():
        missing = sum(1 for r in mine if not r.certificate_ref)
        complete = round(100.0 * (len(mine) - missing) / len(mine), 1) if mine else None
        if missing == len(mine) and mine:
            verdict = "no certificates on file"
        elif missing:
            verdict = "paperwork gaps"
        else:
            verdict = "fully evidenced"
        rows.append(
            CertificateGap(
                course=course,
                passed=len(mine),
                missing_certificate_ref=missing,
                complete_pct=complete,
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.missing_certificate_ref, row.course))


class HoursConcentration(NamedTuple):
    technician_id: int
    total_hours: float
    share_pct: float | None
    courses: int
    verdict: str


def hours_concentration(store: Store) -> list[HoursConcentration]:
    """Training hours per technician as a share of the whole.

    Hours concentrated on the already-senior bench widen
    the gap the training budget exists to close. Share
    makes that visible in one column.
    """
    records = _records(store)
    total_hours = sum(r.hours for r in records)
    grouped: dict[int, list[TrainingRecord]] = {}
    for record in records:
        grouped.setdefault(record.technician_id, []).append(record)
    rows: list[HoursConcentration] = []
    for technician_id, mine in grouped.items():
        hours = round(sum(r.hours for r in mine), 1)
        share = round(100.0 * hours / total_hours, 1) if total_hours else None
        if share is not None and share >= 40 and len(grouped) > 2:
            verdict = "training concentrated here"
        elif hours == 0:
            verdict = "recorded without hours"
        else:
            verdict = "ordinary share"
        rows.append(
            HoursConcentration(
                technician_id=technician_id,
                total_hours=hours,
                share_pct=share,
                courses=len(mine),
                verdict=verdict,
            )
        )
    return sorted(rows, key=lambda row: (-row.total_hours, row.technician_id))
