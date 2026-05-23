"""The SQL identifier allowlists refuse anything unlisted."""

import pytest

from truemark.errors import ValidationError
from truemark.sql_ident import (
    breakdown_column,
    checked_identifier,
    invoice_alias,
    plain_identifier,
    transfer_kind,
)


def test_invoice_alias_accepts_both_registered_aliases() -> None:
    assert invoice_alias("i") == "i"
    assert invoice_alias("inv") == "inv"


@pytest.mark.parametrize("bad", ["x", "i; DROP TABLE invoices", "i ", "", "I"])
def test_invoice_alias_refuses_unlisted_text(bad: str) -> None:
    with pytest.raises(ValidationError, match="invoice alias"):
        invoice_alias(bad)


def test_breakdown_column_accepts_severity_and_entity_kind() -> None:
    assert breakdown_column("severity") == "severity"
    assert breakdown_column("entity_kind") == "entity_kind"


@pytest.mark.parametrize("bad", ["status", "severity, entity_kind", "1=1"])
def test_breakdown_column_refuses_other_columns(bad: str) -> None:
    with pytest.raises(ValidationError, match="breakdown column"):
        breakdown_column(bad)


def test_transfer_kind_accepts_standard_and_instrument() -> None:
    assert transfer_kind("standard") == "standard"
    assert transfer_kind("instrument") == "instrument"
    with pytest.raises(ValidationError, match="transfer kind"):
        transfer_kind("customer")


def test_checked_identifier_names_the_choices_it_refused() -> None:
    with pytest.raises(ValidationError) as caught:
        checked_identifier("weekly", ("daily", "monthly"), label="cadence")
    assert "daily, monthly" in str(caught.value)


def test_plain_identifier_accepts_a_bare_column_name() -> None:
    assert plain_identifier("valid_to_2", label="column") == "valid_to_2"


@pytest.mark.parametrize("bad", ["valid-to", "valid to", "2valid", "valid;--", ""])
def test_plain_identifier_refuses_punctuation_and_spaces(bad: str) -> None:
    with pytest.raises(ValidationError, match="column"):
        plain_identifier(bad, label="column")
