"""Proficiency testing / interlaboratory comparison rounds.

A round fixes the assigned value, its expanded uncertainty and
sigma_pt up front; participant results are recorded while the
round is open and scored on read with exact decimal arithmetic
(see proficiency_stats). Closing a round freezes its results.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from truemark import records
from truemark.branches import require_active_branch
from truemark.dates import parse_date
from truemark.errors import InvalidTransitionError, ValidationError
from truemark.store import Store
from truemark.validation import (
    decimal_text,
    optional_text,
    parse_decimal,
    parse_non_negative_decimal,
    parse_positive_decimal,
    require_code,
    require_text,
)


class PtRound(NamedTuple):
    id: int
    code: str
    title: str
    measurand: str
    unit: str
    provider: str
    assigned_value: Decimal
    assigned_uncertainty: Decimal
    sigma_pt: Decimal
    status: str
    opened_on: date | None = None
    closed_on: date | None = None
    branch_id: int | None = None


class PtResult(NamedTuple):
    id: int
    round_id: int
    participant_code: str
    participant_name: str
    is_own_lab: bool
    value: Decimal
    uncertainty: Decimal
    reported_on: date
    corrective_action: str = ""
    nonconformance_id: int | None = None


_ROUND_COLUMNS = (
    "id, code, title, measurand, unit, provider, assigned_value,"
    " assigned_uncertainty, sigma_pt, status, opened_on, closed_on, branch_id"
)
_RESULT_COLUMNS = (
    "id, round_id, participant_code, participant_name, is_own_lab, value,"
    " uncertainty, reported_on, corrective_action, nonconformance_id"
)


def create_round(
    store: Store,
    *,
    actor: str,
    code: str,
    title: str,
    measurand: str,
    unit: str,
    assigned_value: str,
    assigned_uncertainty: str,
    sigma_pt: str,
    provider: str = "",
    branch_id: int | None = None,
) -> PtRound:
    cleaned_code = require_code("code", code)
    values = (
        parse_decimal("assigned_value", assigned_value),
        parse_non_negative_decimal("assigned_uncertainty", assigned_uncertainty),
        parse_positive_decimal("sigma_pt", sigma_pt),
    )
    if branch_id is not None:
        require_active_branch(store, branch_id)
    with store.mutation(actor) as actor:
        records.ensure_unique_code(store, "pt_rounds", cleaned_code, "PT round")
        round_id = store.insert(
            "INSERT INTO pt_rounds (code, title, measurand, unit, provider,"
            " assigned_value, assigned_uncertainty, sigma_pt, branch_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                cleaned_code,
                require_text("title", title),
                require_text("measurand", measurand, max_length=120),
                require_text("unit", unit, max_length=32),
                optional_text("provider", provider, max_length=120),
                decimal_text(values[0]),
                decimal_text(values[1]),
                decimal_text(values[2]),
                branch_id,
            ),
        )
        records.audit_created(
            store, actor=actor, entity_type="pt_round", entity_id=round_id, code=cleaned_code
        )
    return get_round(store, round_id)


def get_round(store: Store, round_id: int) -> PtRound:
    return records.get_record(store, PtRound, "pt_rounds", _ROUND_COLUMNS, round_id, "PT round")


def list_rounds(
    store: Store, *, status: str | None = None, limit: int | None = None, offset: int = 0
) -> list[PtRound]:
    if status is not None and status not in ("draft", "open", "closed"):
        raise ValidationError(f"unknown PT round status: {status}")
    return records.list_page(
        store,
        PtRound,
        f"SELECT {_ROUND_COLUMNS} FROM pt_rounds WHERE (? IS NULL OR status = ?) ORDER BY code",
        (status, status),
        limit=limit,
        offset=offset,
    )


def _transition(
    store: Store, *, actor: str, round_id: int, from_status: str, to_status: str, on: str
) -> PtRound:
    day = parse_date("on", on)
    column = "opened_on" if to_status == "open" else "closed_on"
    with store.mutation(actor) as actor:
        pt_round = get_round(store, round_id)
        if pt_round.status != from_status:
            raise InvalidTransitionError(
                f"PT round {pt_round.code} is {pt_round.status}, not {from_status}"
            )
        if to_status == "closed" and pt_round.opened_on is not None and day < pt_round.opened_on:
            raise ValidationError("closed_on is before opened_on")
        store.execute(
            f"UPDATE pt_rounds SET status = ?, {column} = ? WHERE id = ?",
            (to_status, day.isoformat(), round_id),
        )
        records.audit_change(
            store, actor, f"pt_round.{to_status}", "pt_round", round_id, pt_round.code
        )
    return get_round(store, round_id)


def open_round(store: Store, *, actor: str, round_id: int, opened_on: str) -> PtRound:
    return _transition(
        store, actor=actor, round_id=round_id, from_status="draft", to_status="open", on=opened_on
    )


def close_round(store: Store, *, actor: str, round_id: int, closed_on: str) -> PtRound:
    return _transition(
        store, actor=actor, round_id=round_id, from_status="open", to_status="closed", on=closed_on
    )
