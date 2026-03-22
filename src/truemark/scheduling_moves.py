"""Frozen scheduling move suggestions with a guarded apply.

``schedule moves`` is a live report: by the time a manager has
read it, discussed it and come back, the queues may have moved
and the suggestion may be stale. A move run freezes the current
suggestions with an expiry date, so the decision taken in the
meeting is the decision applied later — but only while it is
still true. Applying a line re-checks every guard at apply
time: the run must be in date, the job must still sit with the
technician the suggestion named, and the rebalance guards
(movable status, active competent target, no churn) must still
pass. A line that fails is skipped with its refusal recorded,
never forced through because it was once a good idea.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.jobs import get_job
from truemark.scheduling_optimise import optimisation_report
from truemark.store import Store
from truemark.validation import require_code, require_text
from truemark.workload_balance import apply_rebalance

RUN_STATUSES = ("open", "closed", "expired")
LINE_STATUSES = ("pending", "applied", "skipped", "expired")


class MoveRun(NamedTuple):
    id: int
    code: str
    as_of: date
    expires_on: date
    status: str
    recorded_by: str
    note: str = ""


class MoveLine(NamedTuple):
    id: int
    run_id: int
    job_id: int
    from_technician_id: int
    to_technician_id: int
    estimated_minutes: int
    promised_on: date | None
    backlog_weeks_saved: Decimal
    status: str
    decided_by: str = ""
    decided_on: date | None = None
    detail: str = ""
    rebalance_move_id: int | None = None


_RUN_COLUMNS = "id, code, as_of, expires_on, status, recorded_by, note"
_LINE_COLUMNS = (
    "id, run_id, job_id, from_technician_id, to_technician_id,"
    " estimated_minutes, promised_on, backlog_weeks_saved, status,"
    " decided_by, decided_on, detail, rebalance_move_id"
)


class _Ref(NamedTuple):
    id: int
    code: str


def _ref_id(store: Store, table: str, code: str, label: str) -> int:
    return records.get_by_code(store, _Ref, table, "id, code", code, label).id


def record_move_run(
    store: Store,
    *,
    actor: str,
    code: str,
    as_of: str,
    valid_days: int = 7,
    max_moves: int = 5,
    note: str = "",
) -> MoveRun:
    """Freeze today's improving moves as an applicable run.

    Refused when nothing improves: an empty run would read as a
    decision to do nothing, which the live report already says.
    ``valid_days`` bounds how long the frozen queues may be
    trusted; after ``expires_on`` every pending line is stale.
    """
    cleaned = require_code("code", code)
    on = parse_date("as_of", as_of)
    if isinstance(valid_days, bool) or not isinstance(valid_days, int) or not 0 <= valid_days <= 30:
        raise ValidationError(f"valid_days must be between 0 and 30, got {valid_days!r}")
    report = optimisation_report(store, as_of=as_of, max_moves=max_moves)
    if not report.moves:
        raise BlockedError(f"no improving moves on {as_of}; nothing to freeze")
    expires = on + timedelta(days=valid_days)
    with store.mutation(actor) as actor:
        duplicate = store.query_one(
            "SELECT id FROM move_suggestion_runs WHERE code = ?", (cleaned,)
        )
        if duplicate is not None:
            raise ConflictError(f"move run {cleaned} already recorded")
        run_id = records.insert_fields(
            store,
            "move_suggestion_runs",
            {
                "code": cleaned,
                "as_of": on.isoformat(),
                "expires_on": expires.isoformat(),
                "recorded_by": actor,
                "note": note.strip(),
            },
        )
        for move in report.moves:
            records.insert_fields(
                store,
                "move_suggestion_lines",
                {
                    "run_id": run_id,
                    "job_id": _ref_id(store, "calibration_jobs", move.job_code, "job"),
                    "from_technician_id": _ref_id(
                        store, "technicians", move.from_technician, "technician"
                    ),
                    "to_technician_id": _ref_id(
                        store, "technicians", move.to_technician, "technician"
                    ),
                    "estimated_minutes": move.estimated_minutes,
                    "promised_on": move.promised_on.isoformat() if move.promised_on else None,
                    "backlog_weeks_saved": str(move.backlog_weeks_saved),
                },
            )
        detail = f"{cleaned}:{len(report.moves)} moves until {expires}"
        records.audit_change(store, actor, "schedule.move_run", "move_run", run_id, detail)
    return get_move_run(store, run_id)


def get_move_run(store: Store, run_id: int) -> MoveRun:
    return records.get_record(
        store, MoveRun, "move_suggestion_runs", _RUN_COLUMNS, run_id, "move run"
    )


def get_move_line(store: Store, line_id: int) -> MoveLine:
    return records.get_record(
        store, MoveLine, "move_suggestion_lines", _LINE_COLUMNS, line_id, "move line"
    )


def list_move_runs(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[MoveRun]:
    records.validate_status("move run", status, RUN_STATUSES)
    return records.list_filtered(
        store,
        MoveRun,
        "move_suggestion_runs",
        _RUN_COLUMNS,
        [("status", status)],
        "as_of, code",
        (limit, offset),
    )


def list_move_lines(store: Store, run_id: int, *, status: str | None = None) -> list[MoveLine]:
    get_move_run(store, run_id)
    records.validate_status("move line", status, LINE_STATUSES)
    return records.list_filtered(
        store,
        MoveLine,
        "move_suggestion_lines",
        _LINE_COLUMNS,
        [("run_id", run_id), ("status", status)],
        "id",
        (None, 0),
    )


def _decide_line(
    store: Store,
    *,
    actor: str,
    line_id: int,
    on: date,
    status: str,
    detail: str,
    rebalance_move_id: int | None = None,
) -> MoveLine:
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "move_suggestion_lines",
            line_id,
            {
                "status": status,
                "decided_by": actor,
                "decided_on": on.isoformat(),
                "detail": detail,
                "rebalance_move_id": rebalance_move_id,
            },
        )
        records.audit_change(
            store, actor, f"schedule.move_line_{status}", "move_line", line_id, detail
        )
        line = get_move_line(store, line_id)
        if not list_move_lines(store, line.run_id, status="pending"):
            run = get_move_run(store, line.run_id)
            if run.status == "open":
                records.update_fields(store, "move_suggestion_runs", run.id, {"status": "closed"})
    return get_move_line(store, line_id)


def apply_move_line(store: Store, *, actor: str, line_id: int, on: str, reason: str) -> MoveLine:
    """Apply one frozen suggestion, re-checking every guard live.

    The snapshot names the job and both technicians; if the job
    has since moved, the run has expired, or the rebalance
    guards now refuse, the line is refused here rather than
    applied on stale evidence. The applied move is the audited
    rebalance row, linked back from the line.
    """
    day = parse_date("on", on)
    cleaned = require_text("reason", reason)
    line = get_move_line(store, line_id)
    if line.status != "pending":
        raise ConflictError(f"move line {line_id} is already {line.status}")
    run = get_move_run(store, line.run_id)
    if run.status != "open" or day > run.expires_on:
        raise BlockedError(f"move run {run.code} expired on {run.expires_on}; record a fresh run")
    if day < run.as_of:
        raise ValidationError(f"on {day} predates move run {run.code} as of {run.as_of}")
    job = get_job(store, line.job_id)
    if job.technician_id != line.from_technician_id:
        raise BlockedError(f"job {job.code} no longer sits with the suggested source technician")
    move = apply_rebalance(
        store,
        actor=actor,
        job_id=line.job_id,
        to_technician_id=line.to_technician_id,
        moved_on=on,
        reason=cleaned,
    )
    return _decide_line(
        store,
        actor=actor,
        line_id=line_id,
        on=day,
        status="applied",
        detail=cleaned,
        rebalance_move_id=move.id,
    )


class MoveRunOutcome(NamedTuple):
    run_code: str
    applied: int
    skipped: int
    lines: tuple[MoveLine, ...]


def apply_move_run(
    store: Store, *, actor: str, run_id: int, on: str, reason: str
) -> MoveRunOutcome:
    """Apply every pending line in order, skipping stale ones.

    Lines apply in frozen order because each suggestion assumed
    the ones above it; a refusal is recorded on its line and
    the rest still apply, matching the live suggested batch.
    """
    run = get_move_run(store, run_id)
    require_text("reason", reason)
    decided: list[MoveLine] = []
    for line in list_move_lines(store, run_id, status="pending"):
        try:
            decided.append(
                apply_move_line(store, actor=actor, line_id=line.id, on=on, reason=reason)
            )
        except (BlockedError, ConflictError) as refusal:
            decided.append(
                _decide_line(
                    store,
                    actor=actor,
                    line_id=line.id,
                    on=parse_date("on", on),
                    status="skipped",
                    detail=str(refusal),
                )
            )
    applied = sum(1 for line in decided if line.status == "applied")
    return MoveRunOutcome(run.code, applied, len(decided) - applied, tuple(decided))


def expire_move_runs(store: Store, *, actor: str, as_of: str) -> list[MoveRun]:
    """Expire open runs past their date; pending lines expire too."""
    on = parse_date("as_of", as_of)
    expired: list[MoveRun] = []
    for run in list_move_runs(store, status="open"):
        if run.expires_on >= on:
            continue
        for line in list_move_lines(store, run.id, status="pending"):
            _decide_line(
                store,
                actor=actor,
                line_id=line.id,
                on=on,
                status="expired",
                detail=f"run {run.code} expired on {run.expires_on}",
            )
        with store.mutation(actor) as actor:
            records.update_fields(store, "move_suggestion_runs", run.id, {"status": "expired"})
            records.audit_change(
                store, actor, "schedule.move_run_expired", "move_run", run.id, run.code
            )
        expired.append(get_move_run(store, run.id))
    return expired


class MoveRunSummary(NamedTuple):
    open_runs: int
    closed_runs: int
    expired_runs: int
    pending_lines: int
    applied_lines: int
    skipped_lines: int
    applied_minutes: int


def move_run_summary(store: Store) -> MoveRunSummary:
    row = store.query_one(
        "SELECT"
        " (SELECT COUNT(*) FROM move_suggestion_runs WHERE status = 'open') AS open_runs,"
        " (SELECT COUNT(*) FROM move_suggestion_runs WHERE status = 'closed') AS closed_runs,"
        " (SELECT COUNT(*) FROM move_suggestion_runs WHERE status = 'expired') AS expired_runs,"
        " (SELECT COUNT(*) FROM move_suggestion_lines WHERE status = 'pending') AS pending,"
        " (SELECT COUNT(*) FROM move_suggestion_lines WHERE status = 'applied') AS applied,"
        " (SELECT COUNT(*) FROM move_suggestion_lines WHERE status = 'skipped') AS skipped,"
        " (SELECT COALESCE(SUM(estimated_minutes), 0) FROM move_suggestion_lines"
        "  WHERE status = 'applied') AS minutes"
    )
    if row is None:  # aggregate without GROUP BY always returns a row
        raise ValidationError("move run summary query returned no row")
    return MoveRunSummary(
        int(row["open_runs"]),
        int(row["closed_runs"]),
        int(row["expired_runs"]),
        int(row["pending"]),
        int(row["applied"]),
        int(row["skipped"]),
        int(row["minutes"]),
    )
