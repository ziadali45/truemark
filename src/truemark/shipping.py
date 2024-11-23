"""Shipping label data for returning instruments to customers."""

import csv
import io
from typing import NamedTuple

from truemark.customers import get_customer
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.instruments import get_instrument
from truemark.jobs import get_job
from truemark.store import Store


class ShippingLabel(NamedTuple):
    customer_code: str
    customer_name: str
    address: str
    email: str
    instrument_code: str
    serial: str
    job_code: str
    contents: str


def label_for_instrument(
    store: Store, instrument_id: int, *, job_id: int | None = None
) -> ShippingLabel:
    instrument = get_instrument(store, instrument_id)
    customer = get_customer(store, instrument.customer_id)
    job_code = ""
    if job_id is not None:
        job = get_job(store, job_id)
        if job.instrument_id != instrument_id:
            raise ValidationError(f"job {job.code} is for a different instrument")
        job_code = job.code
    contents = instrument.description or instrument.instrument_type
    if job_code:
        contents = f"{contents} (job {job_code})"
    return ShippingLabel(
        customer_code=customer.code,
        customer_name=customer.name,
        address=customer.address,
        email=customer.email,
        instrument_code=instrument.code,
        serial=instrument.serial,
        job_code=job_code,
        contents=contents,
    )


def labels_csv(labels: list[ShippingLabel]) -> str:
    """Render labels as CSV for a label printer or carrier upload."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "customer_code",
            "customer_name",
            "address",
            "email",
            "instrument_code",
            "serial",
            "job_code",
            "contents",
        ]
    )
    for label in labels:
        writer.writerow(list(label))
    return buffer.getvalue()


def ready_to_ship(store: Store, *, as_of: str) -> list[ShippingLabel]:
    """Labels for completed jobs whose instrument is still in custody.

    A job counts once its latest custody event is a check-in or
    transfer (still with the lab); checked-out instruments drop off.
    The as-of date is accepted for symmetry with other dated reports
    and validated, even though readiness itself is current-state.
    """
    parse_date("as_of", as_of)
    rows = store.query_all(
        """
        SELECT j.id AS job_id, j.instrument_id
        FROM calibration_jobs j
        WHERE j.status = 'completed'
          AND EXISTS (
              SELECT 1 FROM custody_events e
              WHERE e.instrument_id = j.instrument_id
                AND e.event_type != 'check_out'
                AND e.id = (
                    SELECT id FROM custody_events
                    WHERE instrument_id = j.instrument_id
                    ORDER BY occurred_on DESC, id DESC LIMIT 1
                )
          )
        ORDER BY j.completed_on, j.code
        """
    )
    return [
        label_for_instrument(store, int(row["instrument_id"]), job_id=int(row["job_id"]))
        for row in rows
    ]
