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
from truemark.errors import BlockedError, ConflictError, ValidationError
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
    return records.list_filtered(
        store,
        Onboarding,
        "customer_onboardings",
        _COLUMNS,
        [("status", status)],
        "target_on, code",
        page=(limit, offset),
    )


def list_steps(store: Store, onboarding_id: int) -> list[OnboardingStep]:
    """Steps in workflow order; the onboarding must exist.

    Position order is the contract with the customer: intake
    before credit, credit before contract, contract before
    instruments are registered against agreed terms.
    """
    get_onboarding(store, onboarding_id)
    return records.list_filtered(
        store,
        OnboardingStep,
        "onboarding_steps",
        _STEP_COLUMNS,
        [("onboarding_id", onboarding_id)],
        "position",
    )
