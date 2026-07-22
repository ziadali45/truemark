"""Shared validation and scalar helpers for the report modules.

The report modules were split out of the original ``reports`` module at
real seams (summary, revenue, people, aging, forecast, registers); the
small helpers every one of them needs live here once instead of being
copied into each.
"""

from datetime import date

from truemark.errors import ValidationError
from truemark.sql_ident import InvoiceAlias, invoice_alias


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


def invoice_balance_sql(alias: InvoiceAlias = "i") -> str:
    """SQL expression for one invoice's outstanding balance in cents.

    Total of its lines minus payments minus credit notes, correlated
    on the invoice alias. Receivables reports must use this rather
    than summing line totals, which would ignore partial payments.
    The alias is checked against the closed allowlist at runtime as
    well as by type, so composed text can never carry caller input.
    """
    alias = invoice_alias(alias)
    return (
        f"(COALESCE((SELECT SUM(bl.amount_cents) FROM invoice_lines bl"
        f" WHERE bl.invoice_id = {alias}.id), 0) + {alias}.tax_cents"
        f" - COALESCE((SELECT SUM(bp.amount_cents) FROM payments bp"
        f" WHERE bp.invoice_id = {alias}.id), 0)"
        f" - COALESCE((SELECT SUM(bc.amount_cents) FROM credit_notes bc"
        f" WHERE bc.invoice_id = {alias}.id), 0))"
    )


def invoice_collected_sql(alias: InvoiceAlias = "i") -> str:
    """SQL expression for cash collected against one invoice, in cents.

    Payments received, plus the full total for a legacy invoice marked
    paid by hand with no payment or credit records (settled outside
    the system). Credit notes are not cash and never count here.
    """
    alias = invoice_alias(alias)
    payments = (
        f"COALESCE((SELECT SUM(cp.amount_cents) FROM payments cp"
        f" WHERE cp.invoice_id = {alias}.id), 0)"
    )
    credits = (
        f"COALESCE((SELECT SUM(cc.amount_cents) FROM credit_notes cc"
        f" WHERE cc.invoice_id = {alias}.id), 0)"
    )
    total = (
        f"(COALESCE((SELECT SUM(cl.amount_cents) FROM invoice_lines cl"
        f" WHERE cl.invoice_id = {alias}.id), 0) + {alias}.tax_cents)"
    )
    return (
        f"({payments} + CASE WHEN {alias}.status = 'paid'"
        f" AND {payments} = 0 AND {credits} = 0 THEN {total} ELSE 0 END)"
    )
