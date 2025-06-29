"""Monthly job history and the demand expectation derived from it."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from truemark.store import Store


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_months(day: date, months: int) -> date:
    total = day.year * 12 + (day.month - 1) + months
    return date(total // 12, total % 12 + 1, 1)


def period(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def monthly_history(
    store: Store, procedure_id: int, *, as_of: date, history_months: int
) -> list[int]:
    """Jobs received per complete month, oldest first, zeros included."""
    end = month_start(as_of)
    start = add_months(end, -history_months)
    rows = store.query_all(
        "SELECT substr(received_on, 1, 7) AS period, COUNT(*) AS total"
        " FROM calibration_jobs WHERE procedure_id = ?"
        " AND received_on >= ? AND received_on < ? GROUP BY period",
        (procedure_id, start.isoformat(), end.isoformat()),
    )
    counts = {str(row["period"]): int(row["total"]) for row in rows}
    return [counts.get(period(add_months(start, index)), 0) for index in range(history_months)]


def _trend(counts: list[int]) -> Decimal:
    """Least-squares slope per month; zero for a single observation."""
    if len(counts) < 2:
        return Decimal(0)
    n = Decimal(len(counts))
    mean_x = (n - 1) / 2
    mean_y = Decimal(sum(counts)) / n
    numerator = sum(
        (Decimal(index) - mean_x) * (Decimal(count) - mean_y) for index, count in enumerate(counts)
    )
    denominator = sum((Decimal(index) - mean_x) ** 2 for index in range(len(counts)))
    return numerator / denominator if denominator else Decimal(0)


def _round(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def expected_for(counts: list[int], *, months_ahead: int) -> tuple[Decimal, Decimal, Decimal]:
    """Expected, low and high jobs ``months_ahead`` past the history."""
    if not counts:
        return Decimal(0), Decimal(0), Decimal(0)
    mean = Decimal(sum(counts)) / Decimal(len(counts))
    centre = mean + _trend(counts) * Decimal(months_ahead)
    spread = (Decimal(max(counts)) - Decimal(min(counts))) / 2
    expected = max(Decimal(0), centre)
    return _round(expected), _round(max(Decimal(0), expected - spread)), _round(expected + spread)
