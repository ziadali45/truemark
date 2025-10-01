"""Certificate reissue and supersede-chain lineage.

Reissuing covers the non-correction reasons a certificate is
replaced (lost or damaged printout, plain reissue): the
predecessor is marked superseded, never deleted, and a linked
successor is issued through the normal gate. Lineage walks the
chain, resolution finds the certificate in force, and the
circulation report surfaces superseded certificates still
being presented for verification.
"""

from datetime import date
from typing import NamedTuple

from truemark.certificates_amend import (
    certificate_chain,
    require_current,
    supersede_certificate,
)
from truemark.dates import parse_date
from truemark.errors import ValidationError
from truemark.records import list_page
from truemark.specs import Certificate
from truemark.store import Store
from truemark.validation import require_choice, require_text

REISSUE_KINDS = ("reissue", "correction", "lost", "damaged")


class LineageEntry(NamedTuple):
    position: int
    certificate_id: int
    number: str
    issued_on: date
    status: str
    reissue_kind: str
    amendment_reason: str
    supersedes_number: str
    superseded_by_number: str
    superseded_on: date | None
    is_current: bool


class CirculationRow(NamedTuple):
    certificate_id: int
    number: str
    superseded_on: date | None
    current_number: str
    presentations: int
    last_presented_on: date | None
    channels: str


def reissue_certificate(
    store: Store,
    *,
    actor: str,
    certificate_id: int,
    kind: str,
    number: str,
    issued_on: str,
    reason: str,
) -> Certificate:
    """Supersede a current certificate with a reissued successor."""
    kind = require_choice("kind", kind, REISSUE_KINDS)
    original = require_current(store, certificate_id, "reissued")
    issued = parse_date("issued_on", issued_on)
    if issued < original.issued_on:
        raise ValidationError(
            f"issued_on {issued} is before predecessor issue {original.issued_on}"
        )
    return supersede_certificate(
        store,
        actor=actor,
        original=original,
        number=number,
        issued_on=issued.isoformat(),
        reason=require_text("reason", reason, max_length=500),
        kind=kind,
        action="certificate.reissue",
    )


def lineage(store: Store, certificate_id: int) -> list[LineageEntry]:
    """The full chain containing a certificate, oldest first."""
    chain = certificate_chain(store, certificate_id)
    entries: list[LineageEntry] = []
    for index, certificate in enumerate(chain):
        entries.append(
            LineageEntry(
                position=index + 1,
                certificate_id=certificate.id,
                number=certificate.number,
                issued_on=certificate.issued_on,
                status=certificate.status,
                reissue_kind=certificate.reissue_kind,
                amendment_reason=certificate.amendment_reason,
                supersedes_number=chain[index - 1].number if index else "",
                superseded_by_number=(chain[index + 1].number if index + 1 < len(chain) else ""),
                superseded_on=certificate.superseded_on,
                is_current=certificate.status == "current",
            )
        )
    return entries


def resolve_current(store: Store, certificate_id: int) -> Certificate | None:
    """The certificate now in force in this chain, if any.

    A chain whose tail was voided has no current certificate;
    that is reported as None rather than resurrecting a
    superseded predecessor.
    """
    tail = certificate_chain(store, certificate_id)[-1]
    return tail if tail.status == "current" else None


def circulation_report(
    store: Store, *, since: str | None = None, limit: int | None = None, offset: int = 0
) -> list[CirculationRow]:
    """Superseded certificates still presented for verification.

    Only presentations on or after the superseded date count
    (earlier checks were legitimate use of a then-current
    certificate), optionally narrowed further by ``since``.
    """
    since_day = parse_date("since", since) if since else None
    rows = list_page(
        store,
        CirculationRow,
        "SELECT c.id AS certificate_id, c.number, c.superseded_on,"
        " '' AS current_number,"
        " COUNT(ch.id) AS presentations, MAX(ch.checked_on) AS last_presented_on,"
        " COALESCE(GROUP_CONCAT(DISTINCT ch.channel), '') AS channels"
        " FROM certificates c"
        " JOIN verification_codes vc ON vc.certificate_id = c.id"
        " JOIN verification_checks ch ON ch.verification_code_id = vc.id"
        " WHERE c.status = 'superseded'"
        " AND (c.superseded_on IS NULL OR ch.checked_on >= c.superseded_on)"
        " AND (? IS NULL OR ch.checked_on >= ?)"
        " GROUP BY c.id ORDER BY presentations DESC, c.number",
        (since_day.isoformat() if since_day else None,) * 2,
        page=(limit, offset),
    )
    resolved: list[CirculationRow] = []
    for row in rows:
        current = resolve_current(store, row.certificate_id)
        resolved.append(row._replace(current_number=current.number if current else ""))
    return resolved
