"""Booking competency renewals from the coverage forecast.

The forecast names whose competency lapses and when; this module
turns that list into booked sessions before the cliff arrives.
A booking snapshots the expiring record it renews, so a later
assessment cannot rewrite what was booked against. One open
booking per technician and instrument type: the same renewal
booked twice is two seats paid for and one still lapsing.
Completing a booking records the new assessment and links it,
closing the loop from forecast to renewed cover in one trail.
"""

from datetime import date, timedelta
from typing import NamedTuple

from truemark import records
from truemark.competencies import current_competency, record_competency
from truemark.competencies_forecast import renewals_due
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store
from truemark.technicians import get_technician, list_technicians
from truemark.validation import require_code, require_text

BOOKING_STATUSES = ("booked", "completed", "cancelled", "no_show")
MAX_SESSION_LAG_DAYS = 30


class RenewalBooking(NamedTuple):
    id: int
    code: str
    technician_id: int
    instrument_type: str
    competency_id: int
    expires_on: date
    session_on: date
    provider: str
    status: str
    booked_by: str
    booked_on: date
    decided_by: str = ""
    decided_on: date | None = None
    new_competency_id: int | None = None
    note: str = ""


_COLUMNS = (
    "id, code, technician_id, instrument_type, competency_id, expires_on,"
    " session_on, provider, status, booked_by, booked_on, decided_by,"
    " decided_on, new_competency_id, note"
)


def get_booking(store: Store, booking_id: int) -> RenewalBooking:
    return records.get_record(
        store,
        RenewalBooking,
        "competency_renewal_bookings",
        _COLUMNS,
        booking_id,
        "renewal booking",
    )


def book_renewal(
    store: Store,
    *,
    actor: str,
    code: str,
    technician_id: int,
    instrument_type: str,
    session_on: str,
    provider: str,
    booked_on: str,
    note: str = "",
) -> RenewalBooking:
    """Book a renewal session against the current competency.

    Refused without a current record to renew, for a session in
    the past, and for a session more than ``MAX_SESSION_LAG_DAYS``
    after expiry: a gap that long is a lapse to plan around, not
    a renewal. The expiring record is snapshotted on the booking.
    """
    cleaned = require_code("code", code)
    cleaned_type = require_text("instrument_type", instrument_type, max_length=64).lower()
    cleaned_provider = require_text("provider", provider)
    session = parse_date("session_on", session_on)
    booked = parse_date("booked_on", booked_on)
    if session < booked:
        raise ValidationError(f"session_on {session} predates booked_on {booked}")
    technician = get_technician(store, technician_id)
    if not technician.active:
        raise BlockedError(f"technician {technician.code} is inactive")
    current = current_competency(store, technician_id, cleaned_type, on=booked)
    if current is None:
        raise BlockedError(f"{technician.code} has no current {cleaned_type} competency to renew")
    if session > current.expires_on + timedelta(days=MAX_SESSION_LAG_DAYS):
        raise ValidationError(
            f"session {session} is more than {MAX_SESSION_LAG_DAYS} days after "
            f"expiry {current.expires_on}; book earlier or record a fresh assessment"
        )
    with store.mutation(actor) as actor:
        duplicate = store.query_one(
            "SELECT id FROM competency_renewal_bookings WHERE code = ?", (cleaned,)
        )
        if duplicate is not None:
            raise ConflictError(f"renewal booking {cleaned} already recorded")
        open_booking = store.query_one(
            "SELECT code FROM competency_renewal_bookings WHERE technician_id = ?"
            " AND instrument_type = ? AND status = 'booked'",
            (technician_id, cleaned_type),
        )
        if open_booking is not None:
            raise ConflictError(
                f"{technician.code} already has open booking "
                f"{open_booking['code']} for {cleaned_type}"
            )
        booking_id = records.insert_fields(
            store,
            "competency_renewal_bookings",
            {
                "code": cleaned,
                "technician_id": technician_id,
                "instrument_type": cleaned_type,
                "competency_id": current.id,
                "expires_on": current.expires_on.isoformat(),
                "session_on": session.isoformat(),
                "provider": cleaned_provider,
                "booked_by": actor,
                "booked_on": booked.isoformat(),
                "note": note.strip(),
            },
        )
        detail = f"{cleaned}:{technician.code}:{cleaned_type} session {session}"
        records.audit_change(
            store, actor, "competency.renewal_book", "renewal_booking", booking_id, detail
        )
    return get_booking(store, booking_id)


def list_bookings(
    store: Store,
    *,
    status: str | None = None,
    technician_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[RenewalBooking]:
    records.validate_status("renewal booking", status, BOOKING_STATUSES)
    return records.list_filtered(
        store,
        RenewalBooking,
        "competency_renewal_bookings",
        _COLUMNS,
        [("status", status), ("technician_id", technician_id)],
        "session_on, code",
        (limit, offset),
    )


class BookingOutcome(NamedTuple):
    technician_code: str
    instrument_type: str
    booked: bool
    detail: str


def book_renewals_due(
    store: Store,
    *,
    actor: str,
    as_of: str,
    within_days: int = 90,
    session_on: str,
    provider: str,
) -> list[BookingOutcome]:
    """Book every forecast renewal due in the window, skipping booked.

    Codes derive from technician and type, so re-running the
    sweep reports the existing booking instead of doubling it.
    """
    by_code = {tech.code: tech.id for tech in list_technicians(store)}
    outcomes: list[BookingOutcome] = []
    for due in renewals_due(store, as_of=as_of, within_days=within_days):
        code = f"RB-{due.technician_code}-{due.instrument_type}".upper()
        try:
            booking = book_renewal(
                store,
                actor=actor,
                code=code,
                technician_id=by_code[due.technician_code],
                instrument_type=due.instrument_type,
                session_on=session_on,
                provider=provider,
                booked_on=as_of,
            )
        except (BlockedError, ConflictError, ValidationError) as refusal:
            outcomes.append(
                BookingOutcome(due.technician_code, due.instrument_type, False, str(refusal))
            )
        else:
            outcomes.append(
                BookingOutcome(due.technician_code, due.instrument_type, True, booking.code)
            )
    return outcomes


def _decide_booking(
    store: Store,
    *,
    actor: str,
    booking_id: int,
    on: date,
    status: str,
    new_competency_id: int | None = None,
) -> RenewalBooking:
    booking = get_booking(store, booking_id)
    if booking.status != "booked":
        raise ConflictError(f"renewal booking {booking.code} is already {booking.status}")
    if on < booking.booked_on:
        raise ValidationError(f"on {on} predates booking {booking.code} on {booking.booked_on}")
    with store.mutation(actor) as actor:
        records.update_fields(
            store,
            "competency_renewal_bookings",
            booking_id,
            {
                "status": status,
                "decided_by": actor,
                "decided_on": on.isoformat(),
                "new_competency_id": new_competency_id,
            },
        )
        records.audit_change(
            store,
            actor,
            f"competency.renewal_{status}",
            "renewal_booking",
            booking_id,
            booking.code,
        )
    return get_booking(store, booking_id)


def complete_booking(
    store: Store,
    *,
    actor: str,
    booking_id: int,
    on: str,
    level: int,
    new_expires_on: str,
    assessor: str = "",
) -> RenewalBooking:
    """Complete a booking by recording the renewed assessment."""
    day = parse_date("on", on)
    booking = get_booking(store, booking_id)
    if booking.status != "booked":
        raise ConflictError(f"renewal booking {booking.code} is already {booking.status}")
    renewed = record_competency(
        store,
        actor=actor,
        technician_id=booking.technician_id,
        instrument_type=booking.instrument_type,
        level=level,
        assessed_on=on,
        expires_on=new_expires_on,
        assessor=assessor,
    )
    return _decide_booking(
        store,
        actor=actor,
        booking_id=booking_id,
        on=day,
        status="completed",
        new_competency_id=renewed.id,
    )


def cancel_booking(store: Store, *, actor: str, booking_id: int, on: str) -> RenewalBooking:
    return _decide_booking(
        store, actor=actor, booking_id=booking_id, on=parse_date("on", on), status="cancelled"
    )


def mark_no_show(store: Store, *, actor: str, booking_id: int, on: str) -> RenewalBooking:
    booking = get_booking(store, booking_id)
    day = parse_date("on", on)
    if day < booking.session_on:
        raise ValidationError(
            f"booking {booking.code} session is {booking.session_on}; not a no-show yet"
        )
    return _decide_booking(store, actor=actor, booking_id=booking_id, on=day, status="no_show")


class RenewalCoverage(NamedTuple):
    technician_code: str
    instrument_type: str
    expires_on: date
    days_left: int
    sole_holder: bool
    booking_code: str
    session_on: date | None


def renewal_coverage(store: Store, *, as_of: str, within_days: int = 90) -> list[RenewalCoverage]:
    """Forecast renewals with their open booking, or the gap."""
    open_bookings = {
        (row.technician_id, row.instrument_type): row
        for row in list_bookings(store, status="booked")
    }
    by_code = {tech.code: tech.id for tech in list_technicians(store)}
    rows: list[RenewalCoverage] = []
    for due in renewals_due(store, as_of=as_of, within_days=within_days):
        booking = open_bookings.get((by_code[due.technician_code], due.instrument_type))
        rows.append(
            RenewalCoverage(
                due.technician_code,
                due.instrument_type,
                due.expires_on,
                due.days_left,
                due.sole_holder,
                booking.code if booking else "",
                booking.session_on if booking else None,
            )
        )
    return rows


class BookingSummary(NamedTuple):
    booked: int
    completed: int
    cancelled: int
    no_show: int
    overdue_sessions: int


def booking_summary(store: Store, *, as_of: str) -> BookingSummary:
    on = parse_date("as_of", as_of)
    rows = list_bookings(store)
    return BookingSummary(
        booked=sum(1 for row in rows if row.status == "booked"),
        completed=sum(1 for row in rows if row.status == "completed"),
        cancelled=sum(1 for row in rows if row.status == "cancelled"),
        no_show=sum(1 for row in rows if row.status == "no_show"),
        overdue_sessions=sum(1 for row in rows if row.status == "booked" and row.session_on < on),
    )
