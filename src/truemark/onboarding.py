"""Customer onboarding workflow from first contact to first job.

A new customer is ready for calibration work when intake is
complete, credit is checked, terms are signed and instruments
are registered — not when a record merely exists. Steps
complete in position order, so a contract cannot be marked
signed before the credit check it depends on. Required steps
gate the move to active; optional steps may be waived with a
reason when the customer works another way. One in-progress
track per customer, so no owner assumes another checked
credit; abandoning keeps steps and notes for a returning
customer instead of restarting from a blank page.

The target date is a promise to the customer, not an internal
aspiration: overdue onboarding is a sales problem visible in
the register before the customer starts chasing. The owner
named at start carries the whole sequence, even when other
teams do individual steps, because the customer experiences
one laboratory, not five departments. When a step stalls —
credit references unanswered, a contract sitting in legal —
the note on the step is where the next owner looks first, so
write the blocker there rather than in a mailbox. Finishing
onboarding makes the customer active for booking; it does
not create instruments, contracts or credit terms, which stay
in their own registers and are only checked here. That
separation keeps onboarding honest: it records that the
checks happened, in order, with names and dates attached.
"""

from datetime import date
from typing import NamedTuple

from truemark import customers, records, validation
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, NotFoundError, ValidationError
from truemark.store import Store

_COLUMNS = ", ".join(
    (
        "id",
        "code",
        "customer_id",
        "owner",
        "status",
        "started_on",
        "target_on",
        "started_by",
        "finished_on",
        "note",
    )
)
_STEP_COLUMNS = (
    "id, onboarding_id, step_key, title, position, required, status, note, done_by, done_on"
)

# (step_key, title, required) in the order they must complete.
STEPS = (
    ("intake-details", "Intake details and contacts confirmed", True),
    ("credit-check", "Credit check passed or terms agreed", True),
    ("contract-signed", "Service contract signed", True),
    ("instrument-register", "Customer instruments registered", True),
    ("portal-access", "Portal access issued to customer contacts", False),
    ("first-job-booked", "First calibration job booked", False),
)


class Onboarding(NamedTuple):
    id: int
    code: str
    customer_id: int
    owner: str
    status: str
    started_on: date
    target_on: date
    started_by: str
    finished_on: date | None
    note: str


class OnboardingStep(NamedTuple):
    id: int
    onboarding_id: int
    step_key: str
    title: str
    position: int
    required: bool
    status: str
    note: str
    done_by: str
    done_on: date | None


def get_onboarding(store: Store, onboarding_id: int) -> Onboarding:
    return records.get_record(
        store, Onboarding, "customer_onboardings", _COLUMNS, onboarding_id, "onboarding"
    )


def _audit(store: Store, actor: str, action: str, onboarding_id: int, detail: str) -> None:
    records.audit_change(
        store, actor, f"onboarding.{action}", "customer_onboarding", onboarding_id, detail
    )


def start_onboarding(
    store: Store,
    *,
    actor: str,
    customer_id: int,
    code: str,
    owner: str,
    started_on: str,
    target_on: str,
    note: str | None = None,
) -> Onboarding:
    """Start onboarding one customer; one in-progress track per customer."""
    customer = customers.get_customer(store, customer_id)
    if not customer.active:
        raise BlockedError(f"customer {customer.code} is inactive")
    cleaned_code = validation.require_code("code", code)
    cleaned_owner = validation.require_text("owner", owner, max_length=100)
    started = parse_date("started_on", started_on)
    target = parse_date("target_on", target_on)
    if target < started:
        raise ValidationError(f"target_on {target} precedes started_on {started}")
    cleaned_note = validation.optional_text("note", note)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "customer_onboardings", cleaned_code, "onboarding")
        existing = store.query_one(
            "SELECT code FROM customer_onboardings"
            " WHERE customer_id = ? AND status = 'in_progress'",
            (customer_id,),
        )
        if existing is not None:
            raise ConflictError(
                f"customer {customer.code} already onboarding as {existing['code']}"
            )
        onboarding_id = records.insert_fields(
            store,
            "customer_onboardings",
            {
                "code": cleaned_code,
                "customer_id": customer_id,
                "owner": cleaned_owner,
                "started_on": started.isoformat(),
                "target_on": target.isoformat(),
                "started_by": actor,
                "note": cleaned_note,
            },
        )
        for position, (step_key, title, required) in enumerate(STEPS, start=1):
            records.insert_fields(
                store,
                "onboarding_steps",
                {
                    "onboarding_id": onboarding_id,
                    "step_key": step_key,
                    "title": title,
                    "position": position,
                    "required": 1 if required else 0,
                },
            )
        _audit(store, actor, "start", onboarding_id, cleaned_code)
    return get_onboarding(store, onboarding_id)


def list_onboardings(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[Onboarding]:
    """Onboardings by target date, optionally one status only.

    Target-date order puts the promise most at risk at the top
    of the register, where the weekly sales review starts.
    Finished and abandoned tracks stay listed beside the live
    ones unless filtered, because a returning customer search
    should find the earlier attempt without a second query.
    """
    records.validate_status("onboarding", status, ("in_progress", "active", "abandoned"))
    table, order = "customer_onboardings", "target_on, code"
    return records.list_filtered(
        store, Onboarding, table, _COLUMNS, [("status", status)], order, page=(limit, offset)
    )


def list_steps(store: Store, onboarding_id: int) -> list[OnboardingStep]:
    """Steps in workflow order; the onboarding must exist.

    Position order is the contract with the customer: intake
    before credit, credit before contract, contract before
    instruments are registered against agreed terms.
    """
    get_onboarding(store, onboarding_id)
    step_filter = [("onboarding_id", onboarding_id)]
    return records.list_filtered(
        store, OnboardingStep, "onboarding_steps", _STEP_COLUMNS, step_filter, "position"
    )


def _require_in_progress(track: Onboarding) -> None:
    if track.status != "in_progress":
        raise BlockedError(f"onboarding {track.code} is {track.status}")


def _find_step(store: Store, onboarding_id: int, step_key: str) -> OnboardingStep:
    cleaned = validation.require_code("step_key", step_key)
    for step in list_steps(store, onboarding_id):
        if step.step_key == cleaned:
            return step
    raise NotFoundError(f"onboarding step {cleaned!r} not found")


def _set_step(
    store: Store,
    *,
    actor: str,
    onboarding_id: int,
    step_key: str,
    note: str,
    done_on: str,
    target: str,
) -> OnboardingStep:
    track = get_onboarding(store, onboarding_id)
    _require_in_progress(track)
    step = _find_step(store, onboarding_id, step_key)
    if target == "waived" and step.required:
        raise BlockedError(f"required step {step.step_key} cannot be waived")
    if step.status != "pending":
        raise BlockedError(f"onboarding step {step.step_key} is already {step.status}")
    earlier = [
        other
        for other in list_steps(store, onboarding_id)
        if other.position < step.position and other.status == "pending"
    ]
    if earlier:
        names = ", ".join(other.step_key for other in earlier)
        raise BlockedError(f"earlier steps still pending: {names}")
    done = parse_date("done_on", done_on)
    if done < track.started_on:
        raise ValidationError(f"done_on {done} precedes started_on {track.started_on}")
    cleaned_note = validation.require_text("note", note, max_length=500)
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "onboarding_steps",
            step.id,
            {
                "status": target,
                "note": cleaned_note,
                "done_by": actor,
                "done_on": done.isoformat(),
            },
        )
        _audit(store, actor, target, onboarding_id, step.step_key)
    return _find_step(store, onboarding_id, step.step_key)


def complete_step(
    store: Store,
    *,
    actor: str,
    onboarding_id: int,
    step_key: str,
    done_on: str,
    note: str,
) -> OnboardingStep:
    """Complete the next step; earlier pending steps refuse out-of-order work.

    The note is the handover record: which contact confirmed
    intake, which credit reference answered, which contract
    version was signed. A bare tick helps nobody when the
    customer disputes terms six months later, so the note is
    required and names the evidence, not the effort.
    """
    fields = {"note": note, "done_on": done_on, "target": "done"}
    return _set_step(store, actor=actor, onboarding_id=onboarding_id, step_key=step_key, **fields)


def waive_step(
    store: Store,
    *,
    actor: str,
    onboarding_id: int,
    step_key: str,
    reason: str,
    done_on: str,
) -> OnboardingStep:
    """Waive an optional step with a reason, in workflow order.

    Portal access and a first booking are genuinely optional:
    some customers order by purchase order and book when their
    own shutdown calendar allows. Waiving records that choice
    instead of leaving the step pending forever and training
    everyone to ignore the register.
    """
    return _set_step(
        store,
        actor=actor,
        onboarding_id=onboarding_id,
        step_key=step_key,
        note=reason,
        done_on=done_on,
        target="waived",
    )


class OnboardingProgress(NamedTuple):
    onboarding_id: int
    code: str
    status: str
    required_total: int
    required_done: int
    next_step: str
    pending_required: int
    score_pct: int


class OverdueOnboarding(NamedTuple):
    onboarding_id: int
    code: str
    customer_id: int
    owner: str
    target_on: date
    days_overdue: int
    next_step: str


class OnboardingSummary(NamedTuple):
    as_of: date
    in_progress: int
    active: int
    abandoned: int
    overdue: int
    ready_to_finish: int


def onboarding_progress(store: Store, onboarding_id: int) -> OnboardingProgress:
    """Where one track stands: required done, next step, score.

    The next step is the only agenda item that matters in a
    customer call; everything after it is blocked behind it by
    design, and everything before it is evidence already filed.
    """
    track = get_onboarding(store, onboarding_id)
    steps = list_steps(store, onboarding_id)
    required = [step for step in steps if step.required]
    required_done = sum(1 for step in required if step.status == "done")
    pending = [step for step in steps if step.status == "pending"]
    return OnboardingProgress(
        onboarding_id=track.id,
        code=track.code,
        status=track.status,
        required_total=len(required),
        required_done=required_done,
        next_step=pending[0].step_key if pending else "",
        pending_required=sum(1 for step in required if step.status == "pending"),
        score_pct=(100 * required_done // len(required)) if required else 100,
    )


def _finish_track(
    store: Store, actor: str, onboarding_id: int, finished_on: str, note: str, target: str
) -> Onboarding:
    track = get_onboarding(store, onboarding_id)
    _require_in_progress(track)
    finished = parse_date("finished_on", finished_on)
    if finished < track.started_on:
        raise ValidationError(f"finished_on {finished} precedes started_on {track.started_on}")
    cleaned_note = validation.require_text("note", note)
    if target == "active":
        pending = [
            step.step_key
            for step in list_steps(store, onboarding_id)
            if step.required and step.status == "pending"
        ]
        if pending:
            raise BlockedError(f"required steps still pending: {', '.join(pending)}")
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "customer_onboardings",
            onboarding_id,
            {"status": target, "finished_on": finished.isoformat(), "note": cleaned_note},
        )
        _audit(store, actor, target, onboarding_id, cleaned_note)
    return get_onboarding(store, onboarding_id)


def finish_onboarding(
    store: Store, *, actor: str, onboarding_id: int, finished_on: str, note: str
) -> Onboarding:
    """Finish onboarding as active; refused while required steps pend."""
    return _finish_track(store, actor, onboarding_id, finished_on, note, "active")


def abandon_onboarding(
    store: Store, *, actor: str, onboarding_id: int, note: str, finished_on: str
) -> Onboarding:
    """Abandon a track with a reason; steps and notes stay readable."""
    return _finish_track(store, actor, onboarding_id, finished_on, note, "abandoned")


def _next_steps(store: Store) -> dict[int, str]:
    """First pending step per track, in one query for all tracks."""
    rows = store.query_all(
        "SELECT onboarding_id, step_key FROM onboarding_steps"
        " WHERE status = 'pending' ORDER BY onboarding_id, position"
    )
    next_steps: dict[int, str] = {}
    for row in rows:
        next_steps.setdefault(int(row["onboarding_id"]), str(row["step_key"]))
    return next_steps


def _pending_required_counts(store: Store) -> dict[int, int]:
    """Pending required steps per track, counted in one query."""
    rows = store.query_all(
        "SELECT onboarding_id, COUNT(*) AS pending FROM onboarding_steps"
        " WHERE required = 1 AND status = 'pending' GROUP BY onboarding_id"
    )
    return {int(row["onboarding_id"]): int(row["pending"]) for row in rows}


def overdue_onboardings(store: Store, *, as_of: str) -> list[OverdueOnboarding]:
    """In-progress tracks past their target date, most overdue first."""
    on = parse_date("as_of", as_of)
    next_steps = _next_steps(store)
    rows: list[OverdueOnboarding] = []
    for track in list_onboardings(store, status="in_progress"):
        if track.target_on >= on:
            continue
        rows.append(
            OverdueOnboarding(
                onboarding_id=track.id,
                code=track.code,
                customer_id=track.customer_id,
                owner=track.owner,
                target_on=track.target_on,
                days_overdue=(on - track.target_on).days,
                next_step=next_steps.get(track.id, ""),
            )
        )
    return sorted(rows, key=lambda row: (-row.days_overdue, row.code))


def onboarding_summary(store: Store, *, as_of: str) -> OnboardingSummary:
    """Track totals by status, with overdue and ready-to-finish counts.

    Ready-to-finish tracks are pure delay: every required
    check is done and only the finishing call remains, so a
    non-zero count here is a same-day fix for the owner.
    """
    on = parse_date("as_of", as_of)
    tracks = list_onboardings(store)
    live = [track for track in tracks if track.status == "in_progress"]
    pending_required = _pending_required_counts(store)
    return OnboardingSummary(
        as_of=on,
        in_progress=len(live),
        active=sum(1 for track in tracks if track.status == "active"),
        abandoned=sum(1 for track in tracks if track.status == "abandoned"),
        overdue=sum(1 for track in live if track.target_on < on),
        ready_to_finish=sum(1 for track in live if pending_required.get(track.id, 0) == 0),
    )


def customer_history(store: Store, customer_id: int) -> list[Onboarding]:
    """Every onboarding track for one customer, latest first.

    A returning customer reads their earlier abandoned track
    before starting again: the credit note that stopped the
    first attempt is the first question of the second.
    """
    customers.get_customer(store, customer_id)
    history_filter = [("customer_id", customer_id)]
    history_order = "started_on DESC, id DESC"
    return records.list_filtered(
        store, Onboarding, "customer_onboardings", _COLUMNS, history_filter, history_order
    )
