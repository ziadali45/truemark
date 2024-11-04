"""Shared validation and scalar helpers for the report modules.

The report modules were split out of the original ``reports`` module at
real seams (summary, revenue, people, aging, forecast, registers); the
small helpers every one of them needs live here once instead of being
copied into each.
"""

from datetime import date

from truemark.errors import ValidationError


def optional_float(value: float | int | str | None) -> float | None:
    return float(value) if value is not None else None


def optional_int(value: float | int | str | None) -> int | None:
    return int(value) if value is not None else None


def validate_choice(value: str | None, *, field: str, choices: tuple[str, ...]) -> None:
    if value is not None and value not in choices:
        raise ValidationError(f"{field} must be {', '.join(choices)}, got {value!r}")


def validate_horizon(value: int, *, unit: str, maximum: int) -> None:
    if isinstance(value, bool) or not 1 <= value <= maximum:
        raise ValidationError(f"{unit} must be between 1 and {maximum}, got {value!r}")


def validate_range(start: date, end: date) -> None:
    if end < start:
        raise ValidationError(f"end {end} is before start {start}")


def pass_rate(passed: int, total: int) -> float | None:
    """Pass percentage, or ``None`` when nothing was certified yet."""
    return (100.0 * passed / total) if total else None
