"""Renewal bookings from the competency forecast."""

from datetime import date

import pytest

from helpers import ACTOR, make_technician
from truemark.competencies import current_competency, record_competency
from truemark.competencies_booking import (
    book_renewal,
    book_renewals_due,
    booking_summary,
    cancel_booking,
    complete_booking,
    list_bookings,
    mark_no_show,
    renewal_coverage,
)
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store

ON = "2026-12-19"


def _lab(store: Store) -> tuple[int, int]:
    """T-A sole pressure holder expiring soon, T-B torque holder."""
    first = make_technician(store, code="T-A")
    second = make_technician(store, code="T-B")
    record_competency(
        store,
        actor=ACTOR,
        technician_id=first.id,
        instrument_type="pressure",
        level=3,
        assessed_on="2026-01-10",
        expires_on="2027-01-20",
    )
    record_competency(
        store,
        actor=ACTOR,
        technician_id=second.id,
        instrument_type="torque",
        level=2,
        assessed_on="2026-02-01",
        expires_on="2027-02-15",
    )
    return first.id, second.id


def _book(store: Store, technician_id: int, code: str = "RB-1") -> int:
    booking = book_renewal(
        store,
        actor=ACTOR,
        code=code,
        technician_id=technician_id,
        instrument_type="pressure",
        session_on="2027-01-12",
        provider="National Metrology Institute",
        booked_on=ON,
    )
    return booking.id


def test_book_snapshots_expiring_record(store: Store) -> None:
    first, _second = _lab(store)
    booking_id = _book(store, first)
    rows = list_bookings(store, status="booked", technician_id=first)
    assert [row.id for row in rows] == [booking_id]
    assert rows[0].expires_on == date(2027, 1, 20)
    assert rows[0].session_on == date(2027, 1, 12)
    assert rows[0].provider == "National Metrology Institute"


def test_book_refusals(store: Store) -> None:
    first, second = _lab(store)
    _book(store, first)
    with pytest.raises(ConflictError, match="already has open booking"):
        _book(store, first, code="RB-2")
    with pytest.raises(BlockedError, match="no current mass competency"):
        book_renewal(
            store,
            actor=ACTOR,
            code="RB-3",
            technician_id=second,
            instrument_type="mass",
            session_on="2027-01-12",
            provider="NMI",
            booked_on=ON,
        )
    with pytest.raises(ValidationError, match="more than 30 days after expiry"):
        book_renewal(
            store,
            actor=ACTOR,
            code="RB-4",
            technician_id=second,
            instrument_type="torque",
            session_on="2027-04-01",
            provider="NMI",
            booked_on=ON,
        )
    with pytest.raises(ValidationError, match="predates booked_on"):
        book_renewal(
            store,
            actor=ACTOR,
            code="RB-5",
            technician_id=second,
            instrument_type="torque",
            session_on="2026-12-01",
            provider="NMI",
            booked_on=ON,
        )


def test_book_due_sweep_is_idempotent(store: Store) -> None:
    _lab(store)

    def sweep() -> list[tuple[str, bool]]:
        rows = book_renewals_due(
            store,
            actor=ACTOR,
            as_of=ON,
            within_days=90,
            session_on="2027-01-12",
            provider="NMI",
        )
        return [(row.technician_code, row.booked) for row in rows]

    assert sweep() == [("T-A", True), ("T-B", True)]
    assert sweep() == [("T-A", False), ("T-B", False)]
    coverage = renewal_coverage(store, as_of=ON, within_days=90)
    assert [row.booking_code for row in coverage] == ["RB-T-A-PRESSURE", "RB-T-B-TORQUE"]
    assert all(row.sole_holder for row in coverage)


def test_complete_records_renewed_assessment(store: Store) -> None:
    first, _second = _lab(store)
    booking_id = _book(store, first)
    done = complete_booking(
        store,
        actor=ACTOR,
        booking_id=booking_id,
        on="2027-01-12",
        level=4,
        new_expires_on="2028-01-12",
        assessor="external",
    )
    assert done.status == "completed"
    assert done.new_competency_id is not None
    renewed = current_competency(store, first, "pressure", on=date(2027, 6, 1))
    assert renewed is not None and renewed.level == 4
    with pytest.raises(ConflictError, match="already completed"):
        cancel_booking(store, actor=ACTOR, booking_id=booking_id, on="2027-01-13")


def test_cancel_no_show_and_summary(store: Store) -> None:
    first, second = _lab(store)
    first_booking = _book(store, first)
    second_booking = book_renewal(
        store,
        actor=ACTOR,
        code="RB-2",
        technician_id=second,
        instrument_type="torque",
        session_on="2027-01-10",
        provider="NMI",
        booked_on=ON,
    )
    with pytest.raises(ValidationError, match="not a no-show yet"):
        mark_no_show(store, actor=ACTOR, booking_id=second_booking.id, on="2027-01-09")
    cancelled = cancel_booking(store, actor=ACTOR, booking_id=first_booking, on="2026-12-20")
    assert cancelled.status == "cancelled"
    summary = booking_summary(store, as_of="2027-01-15")
    assert (summary.booked, summary.cancelled, summary.overdue_sessions) == (1, 1, 1)
    missed = mark_no_show(store, actor=ACTOR, booking_id=second_booking.id, on="2027-01-15")
    assert missed.status == "no_show"
