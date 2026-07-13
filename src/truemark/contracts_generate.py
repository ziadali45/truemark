"""Due-item listing and periodic job generation for contracts."""

from datetime import date
from typing import NamedTuple

from truemark.contracts import ContractStatus
from truemark.dates import add_months, parse_date
from truemark.jobs import apply_procedure, create_job
from truemark.records import audit_change, list_records
from truemark.store import Store


class DueItem(NamedTuple):
    contract_id: int
    contract_code: str
    item_id: int
    instrument_id: int
    instrument_code: str
    procedure_id: int | None
    interval_months: int
    price_cents: int
    next_due_on: date
    days_overdue: int = 0


_DUE_SQL = """
SELECT c.id AS contract_id, c.code AS contract_code, i.id AS item_id,
       i.instrument_id, inst.code AS instrument_code, i.procedure_id,
       i.interval_months, i.price_cents, i.next_due_on
FROM contract_items i
JOIN service_contracts c ON c.id = i.contract_id
JOIN instruments inst ON inst.id = i.instrument_id
WHERE c.status = 'active' AND i.next_due_on <= ? AND i.next_due_on <= c.ends_on
ORDER BY i.next_due_on, c.code, i.id
"""


def due_items(store: Store, *, as_of: str) -> list[DueItem]:
    on = parse_date("as_of", as_of)
    rows = list_records(store, DueItem, _DUE_SQL, (on.isoformat(),))
    return [row._replace(days_overdue=(on - row.next_due_on).days) for row in rows]


def generate_due_jobs(
    store: Store,
    *,
    actor: str,
    as_of: str,
    technician_id: int | None = None,
    standard_id: int | None = None,
) -> list[str]:
    """Create one job per due item and advance its next due date.

    The job code embeds the contract, item and due month, so a second
    run for the same period cannot duplicate work: the item has
    already advanced past the date.
    """
    on = parse_date("as_of", as_of)
    created: list[str] = []
    # One transaction for the whole run: a failure part-way (for
    # example an incompetent technician assignment) rolls back every
    # job created by this run instead of leaving partial work.
    with store.transaction():
        for item in due_items(store, as_of=as_of):
            created.append(
                _generate_one(
                    store,
                    actor=actor,
                    item=item,
                    on=on,
                    technician_id=technician_id,
                    standard_id=standard_id,
                )
            )
    return created


def _generate_one(
    store: Store,
    *,
    actor: str,
    item: DueItem,
    on: date,
    technician_id: int | None,
    standard_id: int | None,
) -> str:
    code = f"{item.contract_code}-{item.item_id}-{item.next_due_on:%Y%m}"
    job = create_job(
        store,
        actor=actor,
        code=code,
        instrument_id=item.instrument_id,
        received_on=on.isoformat(),
        technician_id=technician_id,
        standard_id=standard_id,
        price_cents=item.price_cents,
        notes=f"Service contract {item.contract_code}",
    )
    if item.procedure_id is not None:
        apply_procedure(store, actor=actor, job_id=job.id, procedure_id=item.procedure_id)
    next_due = item.next_due_on
    while next_due <= on:
        next_due = add_months(next_due, item.interval_months)
    with store.mutation(actor) as actor:
        store.execute(
            "UPDATE contract_items SET next_due_on = ?, last_job_id = ? WHERE id = ?",
            (next_due.isoformat(), job.id, item.item_id),
        )
        audit_change(store, actor, "contract.generate", "contract", item.contract_id, code)
    return code


def expire_contracts(store: Store, *, actor: str, as_of: str) -> list[str]:
    """Expire active or suspended contracts past their end date."""
    on = parse_date("as_of", as_of)
    rows = store.query_all(
        "SELECT id, code FROM service_contracts"
        " WHERE status IN ('active', 'suspended') AND ends_on < ? ORDER BY code",
        (on.isoformat(),),
    )
    expired: list[str] = []
    with store.mutation(actor) as actor:
        for row in rows:
            store.execute(
                "UPDATE service_contracts SET status = ? WHERE id = ?",
                (ContractStatus.EXPIRED.value, int(row["id"])),
            )
            audit_change(
                store, actor, "contract.expire", "contract", int(row["id"]), str(row["code"])
            )
            expired.append(str(row["code"]))
    return expired


def generate_due_jobs_summary(
    store: Store,
    actor: str,
    as_of: str,
    technician_id: int | None = None,
    standard_id: int | None = None,
) -> dict[str, list[str]]:
    """Due jobs created in one run, labelled for the operator."""
    created = generate_due_jobs(
        store, actor=actor, as_of=as_of, technician_id=technician_id, standard_id=standard_id
    )
    return {"created": created}


def expire_contracts_summary(store: Store, *, actor: str, as_of: str) -> dict[str, list[str]]:
    """Contracts expired in one sweep, labelled for the operator."""
    return {"expired": expire_contracts(store, actor=actor, as_of=as_of)}
