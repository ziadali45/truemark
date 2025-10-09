"""Certificate amendment, voiding and chain lookup.

Amending never edits an issued certificate: the original is marked
superseded and a replacement is issued for the same job through the
normal issuance gate, linked back with the reason. Voiding marks a
certificate void without a replacement. Exactly one current
certificate per job is enforced by a partial unique index.
"""

from truemark.certificates import COLUMNS, get_certificate, issue_certificate
from truemark.errors import BlockedError, ValidationError
from truemark.records import audit_change, list_records
from truemark.specs import Certificate
from truemark.store import Store
from truemark.validation import require_text


def require_current(store: Store, certificate_id: int, verb: str) -> Certificate:
    certificate = get_certificate(store, certificate_id)
    if certificate.status != "current":
        raise BlockedError(
            f"certificate {certificate.number} is {certificate.status};"
            f" only current certificates can be {verb}"
        )
    return certificate


def supersede_certificate(
    store: Store,
    *,
    actor: str,
    original: Certificate,
    number: str,
    issued_on: str,
    reason: str,
    kind: str,
    action: str,
) -> Certificate:
    """Replace a current certificate, linking the successor to it.

    The predecessor is marked superseded on the replacement's
    issue date and never deleted, so the full chain stays
    auditable. The replacement still passes the issuance gate.
    """
    with store.mutation(actor) as actor:
        store.execute(
            "UPDATE certificates SET status = 'superseded', superseded_on = ? WHERE id = ?",
            (issued_on, original.id),
        )
        replacement = issue_certificate(
            store, actor=actor, job_id=original.job_id, number=number, issued_on=issued_on
        )
        store.execute(
            "UPDATE certificates SET supersedes_id = ?, amendment_reason = ?,"
            " reissue_kind = ? WHERE id = ?",
            (original.id, reason, kind, replacement.id),
        )
        detail = f"{original.number} -> {replacement.number} ({kind}): {reason}"
        audit_change(store, actor, action, "certificate", replacement.id, detail)
    return get_certificate(store, replacement.id)


def amend_certificate(
    store: Store,
    *,
    actor: str,
    certificate_id: int,
    number: str,
    issued_on: str,
    reason: str,
) -> Certificate:
    """Supersede a current certificate with a corrected replacement."""
    original = require_current(store, certificate_id, "amended")
    return supersede_certificate(
        store,
        actor=actor,
        original=original,
        number=number,
        issued_on=issued_on,
        reason=require_text("reason", reason, max_length=500),
        kind="amendment",
        action="certificate.amend",
    )


def void_certificate(store: Store, *, actor: str, certificate_id: int, reason: str) -> Certificate:
    """Void a current certificate without issuing a replacement."""
    require_current(store, certificate_id, "voided")
    reason = require_text("reason", reason, max_length=500)
    with store.mutation(actor) as actor:
        store.execute(
            "UPDATE certificates SET status = 'void', amendment_reason = ? WHERE id = ?",
            (reason, certificate_id),
        )
        audit_change(store, actor, "certificate.void", "certificate", certificate_id, reason)
    return get_certificate(store, certificate_id)


def certificate_chain(store: Store, certificate_id: int) -> list[Certificate]:
    """The full amendment chain containing a certificate, oldest first."""
    certificate = get_certificate(store, certificate_id)
    root = certificate
    seen = {root.id}
    while root.supersedes_id is not None:
        root = get_certificate(store, root.supersedes_id)
        if root.id in seen:
            raise ValidationError("certificate amendment chain contains a cycle")
        seen.add(root.id)
    chain = [root]
    while True:
        sql = f"SELECT {COLUMNS} FROM certificates WHERE supersedes_id = ?"
        rows = list_records(store, Certificate, sql, (chain[-1].id,))
        if not rows:
            return chain
        chain.append(rows[0])


def current_certificate(store: Store, job_id: int) -> Certificate | None:
    rows = list_records(
        store,
        Certificate,
        f"SELECT {COLUMNS} FROM certificates WHERE job_id = ? AND status = 'current'",
        (job_id,),
    )
    return rows[0] if rows else None
