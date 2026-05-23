"""Typed allowlists for the SQL identifiers that reach query text.

Values are always bound parameters in this codebase; the only
text ever composed into a query is an identifier — a table
alias, a grouping column, a foreign-key column name. Those
identifiers are internal constants, but a convention is not a
guarantee: a future caller passing user input would silently
become an injection path. This module makes the guarantee
structural. Each identifier family is a ``Literal`` type for
the type checker plus a runtime check that refuses anything
outside the closed set with a typed error, so neither a
refactor nor a new caller can widen the surface by accident.
"""

import re
from typing import Literal, TypeVar

from truemark.errors import ValidationError

# Aliases the invoice balance expression is correlated on.
# ``i`` is the register-wide convention; ``inv`` appears where
# the outer query already binds ``i`` to another table.
InvoiceAlias = Literal["i", "inv"]
INVOICE_ALIASES: tuple[InvoiceAlias, ...] = ("i", "inv")

# Columns a data-quality breakdown may group findings by.
BreakdownColumn = Literal["severity", "entity_kind"]
BREAKDOWN_COLUMNS: tuple[BreakdownColumn, ...] = ("severity", "entity_kind")

# Foreign-key columns on branch transfers, one per entity kind
# that can travel between branches.
TransferKind = Literal["standard", "instrument"]
TRANSFER_KINDS: tuple[TransferKind, ...] = ("standard", "instrument")

_PLAIN_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")

IdentT = TypeVar("IdentT", bound=str)


def checked_identifier(value: str, allowed: tuple[IdentT, ...], *, label: str) -> IdentT:
    """Return ``value`` typed as its family, or refuse it.

    Membership in the closed tuple is the whole check: a plain
    identifier that is not listed is still refused, because the
    list — not the shape — is what callers reviewed.
    """
    for member in allowed:
        if value == member:
            return member
    choices = ", ".join(allowed)
    raise ValidationError(f"unknown {label}: {value!r} (expected one of {choices})")


def invoice_alias(value: str) -> InvoiceAlias:
    """The invoice alias for a composed balance expression."""
    return checked_identifier(value, INVOICE_ALIASES, label="invoice alias")


def breakdown_column(value: str) -> BreakdownColumn:
    """The grouping column for a data-quality breakdown."""
    return checked_identifier(value, BREAKDOWN_COLUMNS, label="breakdown column")


def transfer_kind(value: str) -> TransferKind:
    """The entity kind whose transfer column is composed."""
    return checked_identifier(value, TRANSFER_KINDS, label="transfer kind")


def plain_identifier(value: str, *, label: str) -> str:
    """A bare column name with no punctuation, spaces or keywords.

    For the record plumbing, where the set of columns is the
    schema itself rather than a short list: shape is enforced
    here, membership against the schema stays with the caller.
    """
    if not _PLAIN_IDENTIFIER.match(value):
        raise ValidationError(f"unknown {label}: {value!r}")
    return value
