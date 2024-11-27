"""Quotation lifecycle: send, decline, expire, and accept into jobs."""

from typing import NamedTuple

from truemark.dates import parse_date
from truemark.errors import ConflictError, InvalidTransitionError, ValidationError
from truemark.jobs import apply_procedure, create_job
from truemark.quotations import Quotation, QuotationStatus, get_quotation
from truemark.store import Store
from truemark.validation import page_clause

TRANSITIONS: dict[QuotationStatus, frozenset[QuotationStatus]] = {
    QuotationStatus.DRAFT: frozenset(
        {QuotationStatus.SENT, QuotationStatus.DECLINED, QuotationStatus.EXPIRED}
    ),
    QuotationStatus.SENT: frozenset(
        {QuotationStatus.ACCEPTED, QuotationStatus.DECLINED, QuotationStatus.EXPIRED}
    ),
    QuotationStatus.ACCEPTED: frozenset(),
    QuotationStatus.DECLINED: frozenset(),
    QuotationStatus.EXPIRED: frozenset(),
}


def transition_quotation(
    store: Store, *, actor: str, quotation_id: int, target: QuotationStatus
) -> Quotation:
    with store.mutation(actor) as actor:
        quote = get_quotation(store, quotation_id)
        if target not in TRANSITIONS[quote.status]:
            raise InvalidTransitionError(
                f"quotation {quote.code} cannot move from {quote.status.value} to {target.value}"
            )
        if target is QuotationStatus.SENT and not quote.lines:
            raise ValidationError(f"quotation {quote.code} has no lines to send")
        if target is QuotationStatus.ACCEPTED:
            raise ValidationError("accept via accept_quotation so jobs are created")
        store.execute("UPDATE quotations SET status = ? WHERE id = ?", (target.value, quotation_id))
        store.audit(
            actor=actor,
            action=f"quotation.{target.value}",
            entity_type="quotation",
            entity_id=quotation_id,
            detail=quote.code,
        )
    return get_quotation(store, quotation_id)


def expire_quotations(store: Store, *, actor: str, as_of: str) -> list[str]:
    """Expire draft/sent quotations past their validity date."""
    day = parse_date("as_of", as_of)
    expired: list[str] = []
    with store.mutation(actor) as actor:
        rows = store.query_all(
            "SELECT id, code FROM quotations"
            " WHERE status IN ('draft', 'sent') AND valid_until < ? ORDER BY code",
            (day.isoformat(),),
        )
        for row in rows:
            store.execute(
                "UPDATE quotations SET status = 'expired' WHERE id = ?", (int(row["id"]),)
            )
            store.audit(
                actor=actor,
                action="quotation.expired",
                entity_type="quotation",
                entity_id=int(row["id"]),
                detail=str(row["code"]),
            )
            expired.append(str(row["code"]))
    return expired


class AcceptResult(NamedTuple):
    quotation: Quotation
    job_codes: tuple[str, ...]


def accept_quotation(
    store: Store, *, actor: str, quotation_id: int, received_on: str
) -> AcceptResult:
    """Accept a sent quotation, creating one priced job per line.

    Job codes derive from the quotation code (``<quote>-1``,
    ``<quote>-2``, ...). The whole conversion is one transaction: a
    failure on any line leaves the quotation sent and no jobs behind.
    """
    received = parse_date("received_on", received_on)
    job_codes: list[str] = []
    with store.mutation(actor) as actor:
        quote = get_quotation(store, quotation_id)
        if quote.status is not QuotationStatus.SENT:
            raise InvalidTransitionError(
                f"quotation {quote.code} is {quote.status.value}; only sent quotations accept"
            )
        if received > quote.valid_until:
            raise ConflictError(
                f"quotation {quote.code} expired on {quote.valid_until}; re-quote first"
            )
        if not quote.lines:
            raise ValidationError(f"quotation {quote.code} has no lines")
        for index, line in enumerate(quote.lines, start=1):
            job = create_job(
                store,
                actor=actor,
                code=f"{quote.code}-{index}",
                instrument_id=line.instrument_id,
                received_on=received.isoformat(),
                price_cents=line.unit_price_cents,
                notes=f"From quotation {quote.code}: {line.description}",
            )
            if line.procedure_id is not None:
                apply_procedure(store, actor=actor, job_id=job.id, procedure_id=line.procedure_id)
            store.execute("UPDATE quote_lines SET job_id = ? WHERE id = ?", (job.id, line.id))
            job_codes.append(job.code)
        store.execute("UPDATE quotations SET status = 'accepted' WHERE id = ?", (quotation_id,))
        store.audit(
            actor=actor,
            action="quotation.accepted",
            entity_type="quotation",
            entity_id=quotation_id,
            detail=f"{quote.code}:jobs={','.join(job_codes)}",
        )
    return AcceptResult(quotation=get_quotation(store, quotation_id), job_codes=tuple(job_codes))


def list_quotations(
    store: Store,
    *,
    status: QuotationStatus | None = None,
    customer_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Quotation]:
    clause, page_params = page_clause(limit, offset)
    rows = store.query_all(
        f"SELECT id FROM quotations WHERE (? IS NULL OR status = ?)"
        f" AND (? IS NULL OR customer_id = ?) ORDER BY issued_on, code{clause}",
        (
            status.value if status else None,
            status.value if status else None,
            customer_id,
            customer_id,
            *page_params,
        ),
    )
    return [get_quotation(store, int(row["id"])) for row in rows]
