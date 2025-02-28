"""Notification generators: due reminders, certificates, digests.

Each generator creates one batch and queues notices with dedupe
keys that include the entity and the relevant date, so running
the same generator twice for the same day queues nothing new,
while a later run for a new due date queues fresh notices.
"""

from datetime import date
from typing import NamedTuple

from truemark.customers import get_customer, get_customer_by_code
from truemark.dates import parse_date
from truemark.notifications import create_batch, queue_notice
from truemark.scheduling import due_instruments, overdue_escalations
from truemark.store import Store


class GenerationResult(NamedTuple):
    batch_id: int
    batch_code: str
    queued: int
    skipped_duplicates: int


def _recipient(store: Store, customer_id: int) -> str:
    customer = get_customer(store, customer_id)
    return customer.email or customer.code


def generate_due_reminders(
    store: Store, *, actor: str, code: str, as_of: str, within_days: int = 30
) -> GenerationResult:
    """One reminder per instrument due inside the horizon."""
    day = parse_date("as_of", as_of)
    batch = create_batch(
        store, actor=actor, code=code, kind="due_reminder", created_on=day.isoformat()
    )
    queued = skipped = 0
    for due in due_instruments(store, as_of=day, within_days=within_days):
        when = "overdue since" if due.overdue else "due on"
        notice = queue_notice(
            store,
            actor=actor,
            batch_id=batch.id,
            dedupe_key=f"due:{due.instrument_id}:{due.next_due_on.isoformat()}",
            recipient=_recipient(store, due.customer_id),
            subject=f"Calibration {when} {due.next_due_on} for {due.code}",
            body=(
                f"Instrument {due.code} ({due.description}) is {when}"
                f" {due.next_due_on.isoformat()}"
                f" ({abs(due.days_until_due)} days"
                f" {'overdue' if due.overdue else 'from now'})."
                " Please book its calibration."
            ),
            entity_type="instrument",
            entity_id=due.instrument_id,
        )
        queued, skipped = queued + (notice is not None), skipped + (notice is None)
    return GenerationResult(batch.id, batch.code, queued, skipped)


def generate_certificate_ready(
    store: Store, *, actor: str, code: str, as_of: str, since_days: int = 7
) -> GenerationResult:
    """One notice per current certificate issued in the window."""
    day = parse_date("as_of", as_of)
    batch = create_batch(
        store, actor=actor, code=code, kind="certificate_ready", created_on=day.isoformat()
    )
    rows = store.query_all(
        "SELECT cert.id AS cert_id, cert.number AS number, cert.result AS result,"
        " cert.issued_on AS issued_on, cert.next_due_on AS next_due_on,"
        " j.code AS job_code, i.code AS instrument_code, i.customer_id AS customer_id"
        " FROM certificates cert"
        " JOIN calibration_jobs j ON j.id = cert.job_id"
        " JOIN instruments i ON i.id = j.instrument_id"
        " WHERE cert.status = 'current'"
        " AND cert.issued_on > date(?, ?) AND cert.issued_on <= ?"
        " ORDER BY cert.issued_on, cert.number",
        (day.isoformat(), f"-{since_days} days", day.isoformat()),
    )
    queued = skipped = 0
    for row in rows:
        notice = queue_notice(
            store,
            actor=actor,
            batch_id=batch.id,
            dedupe_key=f"certificate:{int(row['cert_id'])}",
            recipient=_recipient(store, int(row["customer_id"])),
            subject=f"Certificate {row['number']} ready for {row['instrument_code']}",
            body=(
                f"Calibration job {row['job_code']} is complete."
                f" Certificate {row['number']} ({row['result']}) was issued"
                f" {row['issued_on']}; next calibration due {row['next_due_on']}."
            ),
            entity_type="certificate",
            entity_id=int(row["cert_id"]),
        )
        queued, skipped = queued + (notice is not None), skipped + (notice is None)
    return GenerationResult(batch.id, batch.code, queued, skipped)


def generate_overdue_digest(store: Store, *, actor: str, code: str, as_of: str) -> GenerationResult:
    """One digest per customer with jobs past their promised date."""
    day: date = parse_date("as_of", as_of)
    batch = create_batch(
        store, actor=actor, code=code, kind="overdue_digest", created_on=day.isoformat()
    )
    by_customer: dict[str, list[str]] = {}
    worst: dict[str, int] = {}
    for item in overdue_escalations(store, as_of=day):
        line = (
            f"- {item.code}: promised {item.promised_on.isoformat()},"
            f" {item.days_overdue} days overdue ({item.level})"
        )
        by_customer.setdefault(item.customer_code, []).append(line)
        worst[item.customer_code] = max(worst.get(item.customer_code, 0), item.days_overdue)
    queued = skipped = 0
    for customer_code in sorted(by_customer):
        lines = by_customer[customer_code]
        notice = queue_notice(
            store,
            actor=actor,
            batch_id=batch.id,
            dedupe_key=f"overdue:{customer_code}:{day.isoformat()}",
            recipient=customer_code,
            subject=(
                f"{len(lines)} overdue calibration job(s), worst {worst[customer_code]} days late"
            ),
            body="Jobs past their promised date:\n" + "\n".join(lines),
            entity_type="customer",
            entity_id=get_customer_by_code(store, customer_code).id,
        )
        queued, skipped = queued + (notice is not None), skipped + (notice is None)
    return GenerationResult(batch.id, batch.code, queued, skipped)
