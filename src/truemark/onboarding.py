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

from truemark import records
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
