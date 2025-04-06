"""Subcontracted calibration to external laboratories.

Work the laboratory cannot do itself is sent out under a
subcontract order tied to the job, with the external
certificate reference recorded on return. One open order per
job; a completed job cannot be sent out.
"""

from datetime import date
from typing import NamedTuple

from truemark import records
from truemark.dates import optional_date, parse_date
from truemark.errors import BlockedError, ValidationError
from truemark.jobs import get_job
from truemark.store import Store
from truemark.validation import require_code, require_text


class Subcontractor(NamedTuple):
    id: int
    code: str
    name: str
    accreditation: str
    active: bool


class SubcontractOrder(NamedTuple):
    id: int
    code: str
    job_id: int
    subcontractor_id: int
    sent_on: date
    promised_on: date | None
    returned_on: date | None
    result: str
    certificate_ref: str
    status: str


_SUB_COLUMNS = "id, code, name, accreditation, active"
_ORDER_COLUMNS = (
    "id, code, job_id, subcontractor_id, sent_on, promised_on,"
    " returned_on, result, certificate_ref, status"
)
RESULTS = ("pass", "fail", "indeterminate")


def create_subcontractor(
    store: Store, *, actor: str, code: str, name: str, accreditation: str = ""
) -> Subcontractor:
    cleaned = require_code("code", code)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "subcontractors", cleaned, "subcontractor")
        sub_id = records.insert_fields(
            store,
            "subcontractors",
            {
                "code": cleaned,
                "name": require_text("name", name),
                "accreditation": accreditation.strip(),
            },
        )
        records.audit_created(
            store, actor=actor, entity_type="subcontractor", entity_id=sub_id, code=cleaned
        )
    return get_subcontractor(store, sub_id)


def get_subcontractor(store: Store, subcontractor_id: int) -> Subcontractor:
    return records.get_record(
        store, Subcontractor, "subcontractors", _SUB_COLUMNS, subcontractor_id, "subcontractor"
    )


def list_subcontractors(store: Store) -> list[Subcontractor]:
    return records.list_filtered(store, Subcontractor, "subcontractors", _SUB_COLUMNS, [], "code")


def send_job(
    store: Store,
    *,
    actor: str,
    code: str,
    job_id: int,
    subcontractor_id: int,
    sent_on: str,
    promised_on: str | None = None,
) -> SubcontractOrder:
    cleaned = require_code("code", code)
    sent = parse_date("sent_on", sent_on)
    promised = optional_date("promised_on", promised_on)
    if promised is not None and promised < sent:
        raise ValidationError("promised_on must not be before sent_on")
    with store.mutation(actor) as actor:
        job = get_job(store, job_id)
        if job.status.value in ("completed", "cancelled"):
            raise BlockedError(f"job {job.code} is {job.status.value}, cannot subcontract")
        subcontractor = get_subcontractor(store, subcontractor_id)
        if not subcontractor.active:
            raise BlockedError(f"subcontractor {subcontractor.code} is inactive")
        open_order = store.query_one(
            "SELECT code FROM subcontract_orders WHERE job_id = ? AND status = 'sent'",
            (job_id,),
        )
        if open_order is not None:
            raise BlockedError(f"job {job.code} already out under {open_order['code']}")
        records.ensure_unique_code(store, "subcontract_orders", cleaned, "subcontract order")
        order_id = records.insert_fields(
            store,
            "subcontract_orders",
            {
                "code": cleaned,
                "job_id": job_id,
                "subcontractor_id": subcontractor_id,
                "sent_on": sent.isoformat(),
                "promised_on": promised.isoformat() if promised else None,
            },
        )
        records.audit_change(store, actor, "subcontract.send", "calibration_job", job_id, cleaned)
    return get_order(store, order_id)


def get_order(store: Store, order_id: int) -> SubcontractOrder:
    return records.get_record(
        store, SubcontractOrder, "subcontract_orders", _ORDER_COLUMNS, order_id, "subcontract order"
    )


def list_orders(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[SubcontractOrder]:
    records.validate_status("subcontract order", status, ("sent", "returned", "cancelled"))
    return records.list_filtered(
        store,
        SubcontractOrder,
        "subcontract_orders",
        _ORDER_COLUMNS,
        [("status", status)],
        "sent_on DESC, code",
        (limit, offset),
    )


def return_order(
    store: Store,
    *,
    actor: str,
    order_id: int,
    returned_on: str,
    result: str,
    certificate_ref: str,
) -> SubcontractOrder:
    if result not in RESULTS:
        raise ValidationError(f"result must be one of: {', '.join(RESULTS)}")
    reference = require_text("certificate_ref", certificate_ref, max_length=200)
    returned = parse_date("returned_on", returned_on)
    with store.mutation(actor) as actor:
        order = get_order(store, order_id)
        records.require_status("subcontract order", order.code, order.status, "sent")
        if returned < order.sent_on:
            raise ValidationError("returned_on must not be before sent_on")
        records.update_fields(
            store,
            "subcontract_orders",
            order_id,
            {
                "status": "returned",
                "returned_on": returned.isoformat(),
                "result": result,
                "certificate_ref": reference,
            },
        )
        records.audit_change(
            store, actor, "subcontract.return", "calibration_job", order.job_id, order.code
        )
    return get_order(store, order_id)


def overdue_orders(store: Store, *, as_of: str) -> list[SubcontractOrder]:
    day = parse_date("as_of", as_of)
    return records.list_records(
        store,
        SubcontractOrder,
        f"SELECT {_ORDER_COLUMNS} FROM subcontract_orders"
        " WHERE status = 'sent' AND promised_on IS NOT NULL AND promised_on < ?"
        " ORDER BY promised_on, code",
        (day.isoformat(),),
    )
